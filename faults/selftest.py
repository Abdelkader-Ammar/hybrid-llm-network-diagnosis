"""Test d'acceptation du catalogue (exigence FR2) : chaque panne doit avoir un effet observable,
puis la restauration doit ramener le réseau à son état initial.

Usage : python -m faults.selftest [--all-instances] [F01 F06 ...]
Résultat : data/selftest_<topo>.json
"""
from __future__ import annotations

import argparse
import json
import time

from faults.injector import DATA_DIR, FaultInjector, load_catalog

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("faults", nargs="*")
    ap.add_argument("--all-instances", action="store_true")
    ap.add_argument("--topo", default="t1")
    a = ap.parse_args()

    inj = FaultInjector(a.topo)
    inj.baseline(refresh=True)
    cat = load_catalog()
    ids = [f.upper() for f in a.faults] or sorted(cat)
    results = []
    for fid in ids:
        n = len(cat[fid]["instances"]) if a.all_instances else 1
        for idx in range(1, n + 1):
            t0 = time.time()
            row = {"scenario": f"{fid}-{idx}", "type": cat[fid]["type"]}
            try:
                fi = inj.inject(fid, idx)
                row["effect"] = fi.expected.get("observed_effect", [])
            except Exception as exc:  # noqa: BLE001
                row["effect"], row["error"] = [], str(exc)
            row["restored"] = inj.restore(fid, idx)
            row["seconds"] = round(time.time() - t0, 1)
            row["ok"] = bool(row["effect"]) and row["restored"]
            results.append(row)
            print(f"  => {row['scenario']:6} effet={'oui' if row['effect'] else 'NON'} "
                  f"restauré={'oui' if row['restored'] else 'NON'} ({row['seconds']} s)", flush=True)
            if not row["restored"]:
                print("  !! arrêt : laboratoire non restauré", flush=True)
                break
        else:
            continue
        break
    out = DATA_DIR / f"selftest_{a.topo}.json"
    out.write_text(json.dumps(results, indent=2, ensure_ascii=False))
    ok = sum(r["ok"] for r in results)
    print(f"\n{ok}/{len(results)} scénarios valides — détail : {out}")
