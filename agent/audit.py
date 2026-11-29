"""Journal d'audit en ajout seul (JSON Lines) : chaque prompt, action, verdict et preuve est rejouable."""
from __future__ import annotations

import json
import time
from pathlib import Path

from lab.common import LAB_DIR

AUDIT_DIR = LAB_DIR.parent / "data" / "audit"


class AuditLogger:
    def __init__(self, name: str = "audit"):
        AUDIT_DIR.mkdir(parents=True, exist_ok=True)
        self.path = AUDIT_DIR / f"{name}.jsonl"

    def log(self, run_id: str, event: str, payload: dict) -> None:
        with self.path.open("a") as f:
            f.write(json.dumps({"t": time.time(), "run_id": run_id, "event": event, **payload},
                               ensure_ascii=False, default=str) + "\n")

    def replay(self, run_id: str) -> list[dict]:
        if not self.path.exists():
            return []
        return [e for e in map(json.loads, self.path.read_text().splitlines()) if e["run_id"] == run_id]
