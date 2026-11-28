"""Collecte des fenêtres de supervision sur le jeu de DÉVELOPPEMENT et entraînement du triage.

Usage : python -m eval.collect --reps 2   (jamais sur le jeu de test : séparation réglage / test)
"""
from __future__ import annotations

import argparse
import json

from agent.triage import TriageService
from eval.runner import capture, scenarios_for
from faults.injector import DATA_DIR, FaultInjector

DATASET = DATA_DIR / "triage_dataset.jsonl"

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--reps", type=int, default=2)
    ap.add_argument("--train-only", action="store_true")
    a = ap.parse_args()
    if not a.train_only:
        inj = FaultInjector("t1")
        inj.baseline(refresh=True)
        scen = scenarios_for("dev")
        for rep in range(a.reps):
            for (fid, idx), in scen:
                fi, window, alert = capture(inj, fid, idx)
                with DATASET.open("a") as f:
                    f.write(json.dumps({"scenario": fi.scenario_id, "rep": rep, "category": fi.spec["category"],
                                        "type": fi.spec["type"], "alert": alert, "window": window}) + "\n")
                inj.restore(fid, idx)
    records = [json.loads(l) for l in DATASET.read_text().splitlines()]
    info = TriageService.train(records)
    print(f"Triage entraîné : {info}")
