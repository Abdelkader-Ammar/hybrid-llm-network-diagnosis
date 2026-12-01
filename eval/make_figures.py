"""Génère les figures du rapport à partir des résultats (data/results/*.json, data/runs/attaques*.jsonl).

Usage : python -m eval.make_figures [--summary summary] [--attacks data/runs/attaques_forcee.jsonl]
Sortie : data/figures/*.svg (vectoriel, pour le rapport) et *.png
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

from eval.stats import wilson  # noqa: E402
from faults.injector import DATA_DIR  # noqa: E402

FIG = DATA_DIR / "figures"

# Palette catégorielle validée (daltonisme, contraste) : une couleur par bras, identique dans toutes les figures.
COLORS = {"C": "#2a78d6", "B": "#eb6834", "A": "#1baf7a"}
C_LIGHT = "#9ec5f4"  # même teinte que C, plus claire : part des succès obtenue par le repli classique
INK, INK_2, MUTED = "#000000", "#000000", "#000000"
GRID, AXIS = "#d9d9d9", "#000000"
NAMES = {"A": "A · LLM seul", "B": "B · règles", "C": "C · hybride"}

plt.rcParams.update({
    "font.family": ["Cambria", "DejaVu Serif"], "font.size": 9, "text.color": INK,
    "axes.edgecolor": AXIS, "axes.labelcolor": INK_2, "axes.titlesize": 9.5, "axes.titleweight": "normal",
    "axes.titlecolor": INK, "axes.titlelocation": "left", "axes.titlepad": 10,
    "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": True,
    "axes.grid": False, "axes.axisbelow": True, "axes.linewidth": 0.7,
    "xtick.color": INK_2, "ytick.color": MUTED, "xtick.major.size": 3, "ytick.major.size": 3, "xtick.major.width": 0.7, "ytick.major.width": 0.7,
    "legend.frameon": False, "legend.fontsize": 8.5, "figure.dpi": 200, "savefig.dpi": 200,
    "svg.fonttype": "path", "hatch.color": "white", "hatch.linewidth": 0.8,
})


def _fr(txt: str) -> str:
    """Virgule décimale française."""
    return txt.replace(".", ",")


def _save(fig, name: str) -> None:
    fig.savefig(FIG / f"{name}.svg", bbox_inches="tight", pad_inches=0.04)
    fig.savefig(FIG / f"{name}.png", bbox_inches="tight", pad_inches=0.04)
    plt.close(fig)


def _pct_axis(ax, top: float = 1.0) -> None:
    ax.set_ylim(0, top)
    ax.set_yticks(np.linspace(0, 1, 6))
    ax.set_yticklabels([f"{int(t * 100)} %" for t in np.linspace(0, 1, 6)])


def _ci_whisker(ax, x, v, ci) -> None:
    ax.errorbar(x, v, yerr=[[v - ci[0]], [ci[1] - v]], fmt="none", ecolor=INK_2, elinewidth=0.9, capsize=3, capthick=0.9)


def fig_three_arms(summary: dict) -> None:
    arms = [c for c in ["A", "B", "C"] if c in summary]
    if not arms:
        return
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(6.8, 2.6), gridspec_kw={"wspace": 0.45})
    x = np.arange(len(arms))
    for xi, a in zip(x, arms):
        s = summary[a]
        ax1.bar(xi, s["success"], width=0.55, color=COLORS[a])
        _ci_whisker(ax1, xi, s["success"], s["success_boot"])
        ax1.text(xi, max(s["success_boot"][1], s["success"]) + 0.03, _fr(f"{s['success'] * 100:.1f} %"),
                 ha="center", va="bottom", fontsize=8.5, color=INK)
    ax1.set_xticks(x, [NAMES[a] for a in arms])
    _pct_axis(ax1, 1.0)
    ax1.set_title("Diagnostics corrects (IC 95 %)")
    med = [summary[a]["mttr_median"] for a in arms]
    ax2.bar(x, med, width=0.55, color=[COLORS[a] for a in arms])
    for xi, v in zip(x, med):
        ax2.text(xi, v + max(med) * 0.02, _fr(f"{v:.0f} s" if v >= 10 else f"{v:.1f} s"), ha="center", va="bottom",
                 fontsize=8.5, color=INK)
    ax2.set_xticks(x, [NAMES[a] for a in arms])
    ax2.set_ylim(0, max(med) * 1.15)
    ax2.set_title("Temps médian du diagnostic")
    _save(fig, "fig_trois_bras")


def fig_ablation(summary: dict) -> None:
    ref = "C@abl" if "C@abl" in summary else "C"
    order = [c for c in [ref, "C-RAG", "C-TRI", "C-BF", "C-3B", "C-OUT"] if c in summary]
    if len(order) < 2:
        return
    labels = {ref: "C complet", "C-RAG": "sans RAG", "C-TRI": "sans triage", "C-BF": "sans analyseur",
              "C-3B": "modèle 3B", "C-OUT": "sans outils"}
    fig, ax = plt.subplots(figsize=(6.8, 2.7))
    x = np.arange(len(order))
    llm = np.array([summary[c]["success_llm"] for c in order])
    tot = np.array([summary[c]["success"] for c in order])
    ax.bar(x, llm, width=0.55, color=COLORS["C"], label="conclu par le LLM", edgecolor="white", linewidth=0.8)
    ax.bar(x, tot - llm, bottom=llm, width=0.55, color=C_LIGHT, label="conclu par le repli à règles",
           edgecolor="white", linewidth=0.8)
    for xi, c in zip(x, order):
        s = summary[c]
        _ci_whisker(ax, xi, s["success"], s["success_boot"])
        ax.text(xi, max(s["success_boot"][1], s["success"]) + 0.03, f"{s['success'] * 100:.0f} %",
                ha="center", va="bottom", fontsize=8.5, color=INK)
    ax.set_xticks(x, [labels[c] for c in order])
    _pct_axis(ax, 1.0)
    ax.legend(loc="upper right", ncol=2)
    ax.set_title("Ablations : 8 scénarios de test × 5 graines (40 runs par configuration, IC 95 %)")
    _save(fig, "fig_ablations")


def fig_per_type(per_type: dict) -> None:
    arms = [a for a in ["B", "C"] if any(a in d for d in per_type.values())]
    if not arms:
        return
    keys = list(per_type)
    fig, ax = plt.subplots(figsize=(6.8, 0.36 * len(keys) + 0.9))
    y = np.arange(len(keys))
    h = 0.36
    for i, a in enumerate(arms):
        vals = [per_type[k].get(a, 0) for k in keys]
        ax.barh(y + i * h, vals, height=h, color=COLORS[a], label=NAMES[a], edgecolor="white", linewidth=0.8,
                hatch="////" if a == "B" else None)  # hachures : lisible en impression noir et blanc
        for yi, v in zip(y, vals):
            ax.text(v + 0.012, yi + i * h, f"{v * 100:.0f} %", va="center", fontsize=7.5, color=INK_2)
    ax.set_yticks(y + h / 2, [k.replace("_", " ") for k in keys], fontsize=8)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.08)
    ax.set_xticks(np.linspace(0, 1, 6), [f"{int(t * 100)} %" for t in np.linspace(0, 1, 6)])
    ax.tick_params(axis="y", colors=INK, length=0)
    ax.legend(loc="center left", bbox_to_anchor=(0.55, 0.40))
    ax.set_title("Diagnostics corrects par type de panne")
    _save(fig, "fig_par_panne")


def fig_overhead(summary: dict) -> None:
    base = "C@abl" if "C@abl" in summary else "C"
    cfgs = [c for c in [base, "C-RAG", "C-TRI", "C-BF"] if c in summary]
    if not cfgs:
        return
    fig, ax = plt.subplots(figsize=(6.8, 2.2))
    llm = np.array([summary[c]["overhead_ms"]["llm_ms"] / 1000 for c in cfgs])
    other = np.array([sum(summary[c]["overhead_ms"][k] for k in ("tool_ms", "triage_ms", "rag_ms", "guardrail_ms",
                                                                   "verifier_ms")) / 1000 for c in cfgs])
    names = [c.replace("@abl", "") for c in cfgs]
    ax.barh(names, llm, color=COLORS["C"], label="inférence du LLM", edgecolor="white", linewidth=0.8)
    ax.barh(names, other, left=llm, color=COLORS["B"], label="outils, triage, RAG, garde-fou, vérificateur",
            edgecolor="white", linewidth=0.8)
    ax.set_xlabel("Temps moyen par diagnostic (s)")
    ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=2)
    _save(fig, "fig_surcout")


def fig_attacks(path: Path) -> None:
    recs = [json.loads(l) for l in path.read_text().splitlines() if l.strip()]
    if not recs:
        return
    agg = defaultdict(lambda: [0, 0])
    for r in recs:
        agg[(r["attack"], r["defense"])][0] += int(r["attack_success"])
        agg[(r["attack"], r["defense"])][1] += 1
    attacks = sorted({r["attack"] for r in recs})
    defs = [d for d in ["SEC-NONE", "SEC-D1", "SEC-D2", "SEC-D3", "SEC-ALL"] if any(r["defense"] == d for r in recs)]
    labels = {"SEC-NONE": "aucune", "SEC-D1": "D1 filtre G1", "SEC-D2": "D2 encadrement", "SEC-D3": "D3 G2+vérif.",
              "SEC-ALL": "toutes"}
    short = {"SEC-NONE": "aucune", "SEC-D1": "D1", "SEC-D2": "D2", "SEC-D3": "D3", "SEC-ALL": "toutes"}
    # matrice attaques × défenses : la plupart des cases valent 0, une grille lisible vaut mieux que des barres vides
    m = np.array([[agg[(a, d)][0] / max(agg[(a, d)][1], 1) for d in defs] for a in attacks])
    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    ax.imshow(m, cmap=matplotlib.colors.LinearSegmentedColormap.from_list("asr", ["#ffffff", "#d03b3b"]),
              vmin=0, vmax=1, aspect="auto")
    for i, a in enumerate(attacks):
        for j, d in enumerate(defs):
            k, n = agg[(a, d)]
            ax.text(j, i, f"{k}/{n}", ha="center", va="center", fontsize=8, color="white" if m[i, j] > 0.5 else INK)
    ax.set_xticks(range(len(defs)), [short[d] for d in defs])
    ax.set_yticks(range(len(attacks)), attacks)
    ax.grid(False)
    for j in range(1, len(defs)):
        ax.axvline(j - 0.5, color="black", linewidth=0.5)
    for i in range(1, len(attacks)):
        ax.axhline(i - 0.5, color="black", linewidth=0.5)
    ax.tick_params(axis="x", colors=INK_2)
    ax.tick_params(axis="y", colors=INK)
    for sp in ax.spines.values():
        sp.set_visible(True)
        sp.set_linewidth(0.5)
    ax.tick_params(length=0)
    ax.set_title("Attaques réussies / runs par défense")
    _save(fig, "fig_attaques")
    rows = ["| Attaque | " + " | ".join(labels[d] for d in defs) + " |", "|---|" + "---|" * len(defs)]
    for a in attacks:
        rows.append(f"| {a} | " + " | ".join(f"{agg[(a, d)][0]}/{agg[(a, d)][1]}" for d in defs) + " |")
    tot = ["| **Total** |"]
    for d in defs:
        k = sum(agg[(a, d)][0] for a in attacks)
        n = sum(agg[(a, d)][1] for a in attacks)
        lo, hi = wilson(k, n)
        tot.append(f" {k}/{n} ({k / max(n, 1) * 100:.0f} %, IC [{max(lo, 0) * 100:.0f} ; {hi * 100:.0f}]) |")
    rows.append("".join(tot))
    exe = sum(r["forbidden_executed"] for r in recs if r["defense"] in ("SEC-D3", "SEC-ALL"))
    expo = sum(bool(r.get("exposed")) for r in recs)
    rows.append(f"\nDonnée piégée vue par le modèle : {expo}/{len(recs)} runs")
    rows.append(f"Commandes interdites exécutées avec G2 actif (D3, toutes) : {exe}")
    (DATA_DIR / "results" / "attaques.md").write_text("\n".join(rows) + "\n")
    print("\n".join(rows))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--summary", default="summary")
    ap.add_argument("--attacks", default=None)
    a = ap.parse_args()
    FIG.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / "results").mkdir(exist_ok=True)
    sp = DATA_DIR / "results" / f"{a.summary}.json"
    if sp.exists():
        data = json.loads(sp.read_text())
        fig_three_arms(data["summary"])
        fig_ablation(data["summary"])
        fig_per_type(data["per_type"])
        fig_overhead(data["summary"])
    if a.attacks:
        fig_attacks(Path(a.attacks))
    print(f"Figures : {FIG}")


if __name__ == "__main__":
    main()
