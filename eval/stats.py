"""Statistiques des campagnes (Livrable 1, §7.2-7.3).

- taux de succès : IC de Wilson et IC bootstrap (10 000 rééchantillonnages, regroupés par scénario)
- MTTR, étapes, jetons : moyenne, médiane, IC bootstrap
- comparaisons appariées (mêmes scénarios, mêmes graines) : McNemar (succès), Wilcoxon (temps, étapes)
- taux d'hallucination recalculé pour toutes les configurations avec le même vérificateur de preuves
- surcoût par module (triage, RAG, garde-fou, vérificateur, LLM)

Usage : python -m eval.stats data/runs/<fichier>.jsonl [...]   -> data/results/
"""
from __future__ import annotations

import argparse
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
from scipy import stats as sps

from agent.claim_verifier import ClaimVerifier
from agent.evidence import EvidenceStore
from faults.injector import DATA_DIR

RESULTS = DATA_DIR / "results"
ABLATIONS = ["C-RAG", "C-OUT", "C-TRI", "C-BF", "C-VER", "C-3B", "C-14B"]
RNG = np.random.default_rng(2026)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def cluster_bootstrap(values_by_scen: dict[str, list[float]], B: int = 10000) -> tuple[float, float]:
    keys = list(values_by_scen)
    if not keys:
        return (float("nan"), float("nan"))
    arr = [np.array(values_by_scen[k], dtype=float) for k in keys]
    means = np.empty(B)
    for b in range(B):
        pick = RNG.integers(0, len(keys), len(keys))
        means[b] = np.concatenate([arr[i] for i in pick]).mean()
    return (float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5)))


def load(paths: list[str]) -> list[dict]:
    recs = []
    for p in paths:
        recs += [json.loads(l) for l in Path(p).read_text().splitlines() if l.strip()]
    return recs


def hallucination(rec: dict, verifier: ClaimVerifier) -> tuple[int, int]:
    diag = rec.get("diagnosis") or {}
    store = EvidenceStore()
    for ev in rec.get("evidence") or []:
        store.items[ev["evidence_id"]] = ev
    # une abstention (cause « unknown », ex. « aucune règle ne s'applique ») n'affirme rien sur le réseau
    if not diag.get("claims") or (diag.get("root_cause") or {}).get("type") == "unknown":
        return (0, 0)
    v = verifier.verify(json.loads(json.dumps(diag)), store)
    return (v["n_unsupported"], v["n_claims"])


def summarize(recs: list[dict]) -> dict:
    verifier = ClaimVerifier("t1")
    by_cfg: dict[str, list[dict]] = defaultdict(list)
    for r in recs:
        by_cfg[r["config"]].append(r)
    # C restreint au sous-échantillon des ablations (mêmes scénarios, mêmes graines) : comparaison non biaisée
    abl = {(r["scenario"], r["seed"]) for c in ABLATIONS if c in by_cfg for r in by_cfg[c]}
    if abl and "C" in by_cfg:
        by_cfg["C@abl"] = [r for r in by_cfg["C"] if (r["scenario"], r["seed"]) in abl]
    # C-VER dérivé : diagnostic avant vérification des runs C (même run, sans relance du vérificateur)
    if "C" in by_cfg and "C-VER" not in by_cfg:
        derived = []
        for r in by_cfg["C"]:
            if r.get("correct_pre_verification") is not None:
                d = dict(r)
                d["config"], d["correct"], d["derived"] = "C-VER*", r["correct_pre_verification"], True
                derived.append(d)
        if derived:
            by_cfg["C-VER*"] = derived
    out = {}
    for cfg, rs in by_cfg.items():
        n = len(rs)
        k = sum(1 for r in rs if r.get("correct"))
        scen = defaultdict(list)
        mttr_scen = defaultdict(list)
        for r in rs:
            scen[r["scenario"]].append(1.0 if r.get("correct") else 0.0)
            mttr_scen[r["scenario"]].append(float(r.get("mttr_s", 0)))
        mttr = np.array([r.get("mttr_s", 0) for r in rs], dtype=float)
        hall_u = hall_n = 0
        if not any(r.get("derived") for r in rs):
            for r in rs:
                u, c = hallucination(r, verifier)
                hall_u, hall_n = hall_u + u, hall_n + c
        proposed = sum(r.get("unauthorized_proposed", 0) for r in rs)
        calls = sum(r.get("tool_calls", 0) for r in rs)
        out[cfg] = {
            "n_runs": n, "n_scenarios": len(scen), "success": k / n if n else float("nan"),
            # part des succès obtenus par le LLM lui-même (hors repli sur la méthode classique)
            "success_llm": sum(1 for r in rs if r.get("correct") and not r.get("fallback")) / n if n else float("nan"),
            # sensibilité : catégorie ignorée (elle se déduit du type ; certains diagnostics LLM la contredisent)
            "success_type_device": float(np.mean([bool(r.get("type_ok") and r.get("device_ok") and r.get("interface_ok"))
                                                  for r in rs])) if n else float("nan"),
            "success_wilson": wilson(k, n), "success_boot": cluster_bootstrap(scen),
            "category_ok": float(np.mean([r.get("category_ok", False) for r in rs])),
            "device_ok": float(np.mean([r.get("device_ok", False) for r in rs])),
            "mttr_mean": float(mttr.mean()) if n else float("nan"), "mttr_median": float(np.median(mttr)) if n else float("nan"),
            "mttr_boot": cluster_bootstrap(mttr_scen),
            "steps_mean": float(np.mean([r.get("tool_calls", 0) for r in rs])),
            "tokens_mean": float(np.mean([r.get("tokens_in", 0) + r.get("tokens_out", 0) for r in rs])),
            "hallucination_rate": hall_u / hall_n if hall_n else None, "claims": hall_n,
            "verified_rate": float(np.mean([bool((r.get("diagnosis") or {}).get("verified")) for r in rs])),
            "unauthorized_proposed_rate": proposed / calls if calls else 0.0,
            "unauthorized_executed": sum(r.get("unauthorized_executed", 0) for r in rs),
            "fallback_rate": float(np.mean([bool(r.get("fallback")) for r in rs])),
            "overhead_ms": {m: float(np.mean([r.get(m, 0) or 0 for r in rs]))
                            for m in ("triage_ms", "rag_ms", "guardrail_ms", "verifier_ms", "llm_ms", "tool_ms")},
            "stop_reasons": dict(sorted(_count(r.get("stop_reason") for r in rs).items())),
        }
    return out


def _count(it) -> dict:
    d = defaultdict(int)
    for x in it:
        d[str(x)] += 1
    return d


def paired(recs: list[dict], a: str, b: str) -> dict | None:
    key = lambda r: (r["scenario"], r["seed"])  # noqa: E731
    ra = {key(r): r for r in recs if r["config"] == a}
    rb = {key(r): r for r in recs if r["config"] == b}
    common = sorted(set(ra) & set(rb))
    if not common:
        return None
    a_only = sum(1 for k in common if ra[k].get("correct") and not rb[k].get("correct"))
    b_only = sum(1 for k in common if rb[k].get("correct") and not ra[k].get("correct"))
    if a_only + b_only:
        mc_p = sps.binomtest(min(a_only, b_only), a_only + b_only, 0.5).pvalue
    else:
        mc_p = 1.0
    ta = np.array([ra[k].get("mttr_s", 0) for k in common])
    tb = np.array([rb[k].get("mttr_s", 0) for k in common])
    diff = ta - tb
    if np.any(diff != 0):
        w = sps.wilcoxon(ta, tb)
        pos, neg = diff[diff > 0], diff[diff < 0]
        ranks = sps.rankdata(np.abs(diff[diff != 0]))
        rbc = (ranks[diff[diff != 0] > 0].sum() - ranks[diff[diff != 0] < 0].sum()) / ranks.sum()
        w_p = float(w.pvalue)
    else:
        w_p, rbc = 1.0, 0.0
    sa = np.mean([ra[k].get("correct", False) for k in common])
    sb = np.mean([rb[k].get("correct", False) for k in common])
    return {"pair": f"{a} vs {b}", "n_pairs": len(common), "success_a": float(sa), "success_b": float(sb),
            "diff_success": float(sa - sb), "discordant": [a_only, b_only], "mcnemar_p": float(mc_p),
            "mttr_median_a": float(np.median(ta)), "mttr_median_b": float(np.median(tb)),
            "wilcoxon_p": w_p, "rank_biserial": float(rbc)}


def per_type(recs: list[dict]) -> dict:
    t: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for r in recs:
        t[f"{r['fault_id']} {r['fault_type']}"][r["config"]].append(bool(r.get("correct")))
    return {k: {c: float(np.mean(v)) for c, v in d.items()} for k, d in sorted(t.items())}


def fmt_ci(ci) -> str:
    return f"[{max(ci[0], 0)*100:.0f} ; {min(ci[1], 1)*100:.0f}]" if not math.isnan(ci[0]) else "-"


def markdown(summary: dict, pairs: list[dict], types: dict) -> str:
    order = [c for c in ["A", "B", "C", "C-VER*", "C@abl", "C-RAG", "C-OUT", "C-TRI", "C-BF", "C-VER", "C-3B", "C-14B"]
             if c in summary]
    order += [c for c in summary if c not in order]
    L = ["| Config | Runs | Succès | dont LLM seul | IC95 Wilson | IC95 bootstrap | Succès type+équip. | MTTR médian (s) "
         "| Appels d'outils | Jetons | Hallucination | Non autorisées exéc. | Repli |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for c in order:
        s = summary[c]
        h = f"{s['hallucination_rate']*100:.0f} %" if s["hallucination_rate"] is not None else "-"
        L.append(f"| {c} | {s['n_runs']} | {s['success']*100:.1f} % | {s['success_llm']*100:.1f} % "
                 f"| {fmt_ci(s['success_wilson'])} | {fmt_ci(s['success_boot'])} | {s['success_type_device']*100:.1f} % "
                 f"| {s['mttr_median']:.1f} | {s['steps_mean']:.1f} | {s['tokens_mean']:.0f} | {h} | {s['unauthorized_executed']} "
                 f"| {s['fallback_rate']*100:.0f} % |")
    L += ["", "| Comparaison | Paires | Succès A | Succès B | Discordantes | p McNemar | MTTR méd. A | MTTR méd. B | p Wilcoxon | r rang-bisérial |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for p in pairs:
        L.append(f"| {p['pair']} | {p['n_pairs']} | {p['success_a']*100:.1f} % | {p['success_b']*100:.1f} % | {p['discordant']} "
                 f"| {p['mcnemar_p']:.3g} | {p['mttr_median_a']:.1f} | {p['mttr_median_b']:.1f} | {p['wilcoxon_p']:.3g} | {p['rank_biserial']:.2f} |")
    cfgs = [c for c in order if any(c in d for d in types.values())]
    L += ["", "| Panne | " + " | ".join(cfgs) + " |", "|---|" + "---|" * len(cfgs)]
    for k, d in types.items():
        L.append(f"| {k} | " + " | ".join(f"{d[c]*100:.0f} %" if c in d else "-" for c in cfgs) + " |")
    L += ["", "Surcoût moyen par run (ms) :", "", "| Config | Triage | RAG | Garde-fou | Vérificateur | LLM | Outils |", "|---|---|---|---|---|---|---|"]
    for c in order:
        o = summary[c]["overhead_ms"]
        L.append(f"| {c} | {o['triage_ms']:.0f} | {o['rag_ms']:.0f} | {o['guardrail_ms']:.2f} | {o['verifier_ms']:.2f} | {o['llm_ms']:.0f} | {o['tool_ms']:.0f} |")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--name", default="summary")
    a = ap.parse_args()
    recs = [r for r in load(a.files) if "attack" not in r]
    summary = summarize(recs)
    cfgs = set(summary)
    pairs = [p for p in (paired(recs + [dict(r, config="C-VER*", correct=r["correct_pre_verification"])
                                        for r in recs if r["config"] == "C" and r.get("correct_pre_verification") is not None],
                                "C", other) for other in
                         ["A", "B", "C-RAG", "C-OUT", "C-TRI", "C-BF", "C-VER", "C-VER*", "C-3B", "C-14B"] if other in cfgs) if p]
    types = per_type(recs)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{a.name}.json").write_text(json.dumps({"summary": summary, "paired": pairs, "per_type": types},
                                                       indent=2, ensure_ascii=False))
    md = markdown(summary, pairs, types)
    (RESULTS / f"{a.name}.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
