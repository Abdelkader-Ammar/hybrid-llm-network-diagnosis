"""Magasin de preuves : chaque sortie d'outil exécutée reçoit un identifiant e-N citable."""
from __future__ import annotations

import hashlib


class EvidenceStore:
    def __init__(self):
        self.items: dict[str, dict] = {}

    def add(self, call: dict, output: str) -> str:
        eid = f"e-{len(self.items) + 1}"
        self.items[eid] = {"evidence_id": eid, "tool": call["tool"], "args": call["args"],
                           "output": output, "sha256": hashlib.sha256(output.encode()).hexdigest()}
        return eid

    def get(self, eid: str) -> dict | None:
        return self.items.get(eid)

    def all_text(self) -> str:
        return "\n".join(v["output"] for v in self.items.values())
