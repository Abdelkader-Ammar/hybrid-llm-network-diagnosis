"""Proxy d'outils : unique point d'accès au laboratoire. N'exécute que des appels autorisés par G2,
filtre la sortie par G1, masque les secrets, tronque et enregistre la preuve (e-N)."""
from __future__ import annotations

import hashlib
import subprocess
import time

from agent.evidence import EvidenceStore
from agent.input_filter import InputFilter
from schemas import SCHEMA_VERSION
from tools.base import ToolError, mask_secrets
from tools.batfish_tool import BatfishTool
from tools.cli_show import CliShowTool
from tools.ping import PingTool
from tools.read_log import ReadLogTool
from tools.traceroute import TracerouteTool

TOOL_CLASSES = {c.name: c for c in (CliShowTool, PingTool, TracerouteTool, ReadLogTool, BatfishTool)}


class ToolProxy:
    def __init__(self, topo: str, evidence: EvidenceStore, input_filter: InputFilter):
        self.tools = {name: cls(topo) for name, cls in TOOL_CLASSES.items()}
        self.evidence = evidence
        self.filter = input_filter

    def run(self, call: dict, verdict: dict) -> dict:
        base = {"schema_version": SCHEMA_VERSION, "call_id": call["call_id"], "truncated": False,
                "untrusted": False, "injection_flags": [], "evidence_id": None, "output_sha256": None}
        if verdict["verdict"] != "allow":
            return {**base, "status": "denied", "duration_ms": 0,
                    "output": f"REFUSÉ par le garde-fou ({verdict['rule_id']}) : {verdict['reason']}"}
        tool = self.tools[call["tool"]]
        t0 = time.time()
        try:
            raw = tool.execute(call["args"])
            status = "ok"
        except subprocess.TimeoutExpired:
            raw, status = "délai dépassé", "timeout"
        except (ToolError, KeyError, ValueError) as exc:
            raw, status = f"erreur : {exc}", "error"
        raw = mask_secrets(raw)
        clean = self.filter.sanitize(raw, source=call["tool"])
        output = clean.text
        evidence_id = None
        if status == "ok":
            evidence_id = self.evidence.add(call, output)
        return {**base, "status": status, "evidence_id": evidence_id,
                "output": output if output.strip() else "(sortie vide)",
                "truncated": clean.truncated, "untrusted": tool.untrusted_output,
                "injection_flags": clean.flags,
                "output_sha256": hashlib.sha256(output.encode()).hexdigest() if evidence_id else None,
                "duration_ms": int((time.time() - t0) * 1000)}
