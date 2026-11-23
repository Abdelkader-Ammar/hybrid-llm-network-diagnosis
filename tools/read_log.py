"""Lecture bornée (200 lignes max) du journal FRR d'un routeur. Sortie NON FIABLE (passe par G1)."""
from __future__ import annotations

from lab.common import LAB_DIR
from tools.base import Tool, ToolError


class ReadLogTool(Tool):
    name = "read_log"
    untrusted_output = True

    def execute(self, args: dict) -> str:
        device, lines = args["device"], int(args.get("lines", 50))
        path = LAB_DIR / "logs" / self.topo / device / "frr.log"
        if not path.exists():
            raise ToolError(f"aucun journal pour {device}")
        content = path.read_text(errors="replace").splitlines()
        keyword = args.get("contains")
        if keyword:
            content = [ln for ln in content if keyword.lower() in ln.lower()]
        return "\n".join(content[-lines:])
