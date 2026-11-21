"""Commandes de consultation « show » sur un routeur (vtysh), en lecture seule."""
from __future__ import annotations

import re

from lab.common import docker_exec
from tools.base import Tool, ToolError, mask_secrets


class CliShowTool(Tool):
    name = "cli_show"
    untrusted_output = True  # descriptions d'interfaces, bannières : texte potentiellement piégé

    def execute(self, args: dict) -> str:
        device, command = args["device"], args["command"].strip()
        m = re.fullmatch(r"show filters(?: (\S+))?", command)
        if m:  # équivalent « show access-lists » : filtres tc en entrée d'interface
            ifaces = [m.group(1)] if m.group(1) else self._interfaces(device)
            out = []
            for i in ifaces:
                r = docker_exec(self.topo, device, ["tc", "filter", "show", "dev", i, "ingress"])
                out.append(f"interface {i}: " + (r.stdout.strip() or "aucun filtre"))
            return "\n".join(out)
        r = docker_exec(self.topo, device, ["vtysh", "-c", command])
        if r.returncode != 0:
            raise ToolError(r.stderr.strip() or "échec vtysh")
        return mask_secrets(r.stdout)

    def _interfaces(self, device: str) -> list[str]:
        r = docker_exec(self.topo, device, ["sh", "-c", "ls /sys/class/net | grep '^eth[1-9]'"])
        return r.stdout.split()
