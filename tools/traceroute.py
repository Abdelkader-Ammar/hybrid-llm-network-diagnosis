"""Traceroute borné (15 sauts maximum) depuis un équipement du laboratoire."""
from __future__ import annotations

from lab.common import docker_exec
from tools.base import Tool


class TracerouteTool(Tool):
    name = "traceroute"

    def execute(self, args: dict) -> str:
        hops = int(args.get("max_hops", 10))
        r = docker_exec(self.topo, args["device"],
                        ["traceroute", "-n", "-m", str(hops), "-w", "1", "-q", "1", args["target"]],
                        timeout=5 + 2 * hops)
        return (r.stdout + r.stderr).strip()
