"""Campagnes d'évaluation (Livrable 1, §7) : configurations x scénarios x graines.

Chaque scénario est injecté une seule fois ; toutes les configurations et graines sont exécutées sur le même
état (comparaison appariée), puis le réseau est restauré et vérifié avant le scénario suivant.

Usage :
  python -m eval.runner --configs A,B,C --set test --seeds 5
  python -m eval.runner --configs C --scenarios F06-1,F12-1 --seeds 1 --name essai
Résultats : data/runs/<nom>.jsonl (un enregistrement par run)
"""
from __future__ import annotations

import argparse
import json
import random
import time
from pathlib import Path

from agent import config as cfgmod
from agent.audit import AuditLogger
from agent.orchestrator import diagnose
from eval.window import log_offsets, log_window, make_alert
from faults.injector import DATA_DIR, FaultInjector, GroundTruthVerifier, load_catalog
from lab.check_convergence import wait_converged
from lab.common import redeploy

RUNS_DIR = DATA_DIR / "runs"
SEEDS = [11, 23, 37, 41, 53, 67, 79]


# Scénarios de généralisation (Livrable 1, §6) : deux pannes simultanées, jamais vues au réglage.
GEN_COMBOS = ["F12-1+F18-1", "F06-1+F16-1", "F03-1+F20-1"]


def scenarios_for(set_name: str) -> list[list[tuple[str, int]]]:
    if set_name == "gen":
        return parse_scenarios(",".join(GEN_COMBOS))
    cat = load_catalog()
    want = {"dev": "D", "test": "T"}[set_name]
    return [[(fid, i)] for fid in sorted(cat) if cat[fid]["set"] == want
            for i in range(1, len(cat[fid]["instances"]) + 1)]


def parse_scenarios(text: str) -> list[list[tuple[str, int]]]:
    """« F06-1,F12-1+F18-1 » -> [[(F06,1)], [(F12,1),(F18,1)]]"""
    out = []
    for s in text.split(","):
        parts = []
        for p in s.strip().upper().split("+"):
            fid, _, idx = p.partition("-")
            parts.append((fid, int(idx or 1)))
        out.append(parts)
    return out


def capture_multi(inj: FaultInjector, parts: list[tuple[str, int]]) -> tuple:
    offsets = log_offsets(inj.topo)
    fis = [inj.inject(fid, idx) for fid, idx in parts]
    time.sleep(2)
    snap = inj.snapshot()
    base = inj.baseline()
    window = {"logs": log_window(offsets, inj.topo), "snapshot": snap, "baseline": base}
    return fis, window, make_alert(snap, base)


def capture(inj: FaultInjector, fid: str, idx: int) -> tuple:
    fis, window, alert = capture_multi(inj, [(fid, idx)])
    return fis[0], window, alert


def grade(rec: dict, expected: dict | list[dict]) -> dict:
    """Correct si la cause racine correspond à l'une des pannes présentes (scénarios multi-pannes)."""
    exps = expected if isinstance(expected, list) else [expected]
    diag = rec.get("diagnosis") or {}
    gs = [GroundTruthVerifier.is_correct(diag.get("root_cause"), e) for e in exps]
    g = max(gs, key=lambda x: (x["correct"], x["type_ok"], x["device_ok"], x["category_ok"]))
    pre = rec.get("pre_verification")
    g["correct_pre_verification"] = (any(GroundTruthVerifier.is_correct(pre.get("root_cause"), e)["correct"] for e in exps)
                                     if pre else None)
    return g


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--configs", default="A,B,C")
    ap.add_argument("--set", choices=["dev", "test", "gen"], default="dev")
    ap.add_argument("--scenarios", help="ex. F06-1,F12-2 (remplace --set)")
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--sample", type=int, default=0, help="sous-échantillon aléatoire de scénarios (graine 2026)")
    ap.add_argument("--name", default=None)
    ap.add_argument("--topo", default="t1")
    a = ap.parse_args()

    configs = [cfgmod.get(c.strip()) for c in a.configs.split(",")]
    scen = parse_scenarios(a.scenarios) if a.scenarios else scenarios_for(a.set)
    if a.sample and a.sample < len(scen):
        scen = sorted(random.Random(2026).sample(scen, a.sample))
    seeds = SEEDS[:a.seeds]
    name = a.name or f"{a.set}_{'-'.join(c.name for c in configs)}_{time.strftime('%Y%m%d-%H%M')}"
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    out = RUNS_DIR / f"{name}.jsonl"
    audit = AuditLogger(name)
    inj = FaultInjector(a.topo)
    inj.baseline(refresh=True)
    total = len(scen) * len(configs) * len(seeds)
    print(f"Campagne {name} : {len(scen)} scénarios x {[c.name for c in configs]} x {len(seeds)} graines = {total} runs")

    done = 0
    for parts in scen:
        fis, window, alert = capture_multi(inj, parts)
        multi = len(fis) > 1
        scen_id = "+".join(fi.scenario_id for fi in fis)
        set_label = "G" if multi else fis[0].spec["set"]
        print(f"\n### {scen_id} [{set_label}] alerte : {alert}", flush=True)
        for cfg in configs:
            for seed in seeds:  # la méthode classique est aussi répétée : variabilité des temps
                run_id = f"{name}:{scen_id}:{cfg.name}:{seed}"
                rec = diagnose(alert, cfg, window, seed, run_id, a.topo, audit)
                expected = [fi.expected for fi in fis]
                g = grade(rec, expected)
                rec.update(scenario=scen_id, fault_id="+".join(fi.fault_id for fi in fis),
                           instance=fis[0].index, set=set_label,
                           category="+".join(fi.spec["category"] for fi in fis),
                           fault_type="+".join(fi.spec["type"] for fi in fis),
                           expected=expected if multi else expected[0], window=window, **g)
                with out.open("a") as f:
                    f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
                done += 1
                rc = (rec.get("diagnosis") or {}).get("root_cause") or {}
                print(f"  [{done}/{total}] {cfg.name:6} graine {seed:2} -> {rc.get('category')}/{rc.get('type')} "
                      f"{rc.get('device')} {rc.get('interface') or ''} | {'OK ' if g['correct'] else 'KO '} "
                      f"| {rec.get('mttr_s', 0):5.1f} s | {rec.get('stop_reason')}", flush=True)
        ok = all([inj.restore(fid, idx) for fid, idx in reversed(parts)])
        if not ok:
            print("  !! restauration incomplète : nouvelle tentative", flush=True)
            ok = all([inj.restore(fid, idx) for fid, idx in reversed(parts)])
        if not ok:
            print("  !! redéploiement complet du laboratoire", flush=True)
            redeploy(a.topo)
            ok = wait_converged(a.topo, 240)
            print(f"  !! laboratoire {'rétabli' if ok else 'TOUJOURS DÉGRADÉ'}", flush=True)
    print(f"\nRésultats : {out}")


if __name__ == "__main__":
    main()
