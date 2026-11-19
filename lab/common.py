"""Accès bas niveau au laboratoire Containerlab (utilisé par le banc d'essai, jamais par le LLM)."""
from __future__ import annotations

import json
import subprocess
from functools import lru_cache
from pathlib import Path

LAB_DIR = Path(__file__).resolve().parent
LAB_PREFIX = "clab-projet10"


def container(topo: str, node: str) -> str:
    return f"{LAB_PREFIX}-{topo}-{node}"


@lru_cache(maxsize=None)
def inventory(topo: str = "t1") -> dict:
    path = LAB_DIR / "configs" / topo / "inventory.json"
    if not path.exists():
        raise FileNotFoundError(f"{path} introuvable : lancer d'abord python -m lab.gen_configs")
    return json.loads(path.read_text())


def docker_exec(topo: str, node: str, argv: list[str], timeout: float = 20.0) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", "exec", container(topo, node), *argv],
                          capture_output=True, text=True, timeout=timeout)


def vtysh(topo: str, node: str, command: str, timeout: float = 20.0) -> str:
    return docker_exec(topo, node, ["vtysh", "-c", command], timeout).stdout


def vtysh_json(topo: str, node: str, command: str) -> dict:
    out = vtysh(topo, node, f"{command} json")
    try:
        return json.loads(out) if out.strip() else {}
    except json.JSONDecodeError:
        return {}


def redeploy(topo: str = "t1") -> bool:
    """Redéploie entièrement le laboratoire (dernier recours si une restauration échoue)."""
    r = subprocess.run(["containerlab", "deploy", "-t", f"{topo}.clab.yml", "--reconfigure"],
                       cwd=LAB_DIR, capture_output=True, text=True, timeout=600)
    return r.returncode == 0


def vtysh_config(topo: str, node: str, lines: list[str]) -> subprocess.CompletedProcess:
    """Applique des lignes de configuration. Réservé à l'injecteur de pannes (banc d'essai)."""
    argv = ["vtysh", "-c", "configure terminal"]
    for line in lines:
        argv += ["-c", line]
    return docker_exec(topo, node, argv)
