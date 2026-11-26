"""Compare le dernier diagnostic interactif à la cause attendue de la panne injectée (oracle).

Usage : python -m faults.verify   (à lancer avant faults.restore)
"""
import json
import sys

from agent.audit import AUDIT_DIR
from faults.injector import DATA_DIR, GroundTruthVerifier

if __name__ == "__main__":
    cur = DATA_DIR / "current_fault.json"
    log = AUDIT_DIR / "interactive.jsonl"
    if not cur.exists():
        sys.exit("Aucune panne injectée en cours (data/current_fault.json absent).")
    if not log.exists():
        sys.exit("Aucun diagnostic interactif trouvé : lancer d'abord python -m agent.orchestrator.")
    fault = json.loads(cur.read_text())
    ends = [e for e in map(json.loads, log.read_text().splitlines()) if e["event"] == "run_end"]
    diag = ends[-1].get("diagnosis") or {}
    g = GroundTruthVerifier.is_correct(diag.get("root_cause"), fault["expected"])
    exp = fault["expected"]
    print(f"Panne : {fault['fault_id']}-{fault['index']}  attendu : {exp['category']}/{exp['type']} sur {exp['devices']}"
          + (f" ({', '.join(exp['interfaces'])})" if exp["interfaces"] else ""))
    rc = diag.get("root_cause") or {}
    print(f"Diagnostic : {rc.get('category')}/{rc.get('type')} sur {rc.get('device')} {rc.get('interface') or ''}")
    print("Résultat : " + ("CORRECT" if g["correct"] else "INCORRECT") + f"  {g}")
