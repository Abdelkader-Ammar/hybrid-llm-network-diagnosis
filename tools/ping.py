"""Ping borné (1 à 5 paquets) depuis un équipement du laboratoire."""
from __future__ import annotations

from lab.common import docker_exec
from tools.base import Tool


class PingTool(Tool):
    name = "ping"

    def execute(self, args: dict) -> str:
        count = int(args.get("count", 3))
        r = docker_exec(self.topo, args["device"], ["ping", "-c", str(count), "-W", "1", args["target"]],
                        timeout=5 + 2 * count)
        return (r.stdout + r.stderr).strip()
