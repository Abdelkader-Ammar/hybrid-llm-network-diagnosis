"""Injection, restauration et vérification des pannes du catalogue (banc d'essai, jamais accessible au LLM).

Classes principales (Livrable 1, Tableau 14) :
  FaultInjector      inject(fault, instance), restore(), wait_effect()
  GroundTruthVerifier is_correct(diagnostic, fault, instance)
"""
from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from lab.check_convergence import bgp_status, ospf_status, wait_converged
from lab.common import LAB_DIR, container, docker_exec, inventory, vtysh

CATALOG_PATH = Path(__file__).resolve().parent / "catalog.yaml"
DATA_DIR = LAB_DIR.parent / "data"

# Pannes de « désaccord » : la cause peut être localisée à l'une ou l'autre extrémité du lien.
MISMATCH_TYPES = {"hello_mismatch", "area_mismatch", "auth_mismatch", "mask_mismatch",
                  "mtu_mismatch", "link_down", "md5_mismatch", "acl_block_routing"}


# Pannes dont la cause n'est pas portée par une interface (l'interface sert seulement à l'injection).
NO_INTERFACE_TYPES = {"static_loop"}


def load_catalog() -> dict:
    return yaml.safe_load(CATALOG_PATH.read_text())["faults"]


@dataclass
class FaultInstance:
    fault_id: str
    index: int                     # 1-based
    spec: dict
    params: dict
    expected: dict = field(default_factory=dict)

    @property
    def scenario_id(self) -> str:
        return f"{self.fault_id}-{self.index}"


def resolve(fault_id: str, index: int, topo: str = "t1") -> FaultInstance:
    """Construit les paramètres d'une instance (adresses, voisin, AS...) à partir de l'inventaire."""
    catalog = load_catalog()
    if fault_id not in catalog:
        raise KeyError(f"panne inconnue : {fault_id}")
    spec = catalog[fault_id]
    if not 1 <= index <= len(spec["instances"]):
        raise IndexError(f"{fault_id} n'a que {len(spec['instances'])} instance(s)")
    inst = dict(spec["instances"][index - 1])
    inv = inventory(topo)
    dev = inv["devices"][inst["device"]]
    params = {k: v for k, v in inst.items() if not isinstance(v, list)}
    params.update(asn=dev.get("asn"), loopback=dev.get("loopback"))
    iface = inst.get("iface")
    if iface:
        ifc = dev["interfaces"][iface]
        addr, plen = ifc["ip"].split("/")
        params.update(addr=addr, plen=plen, peer=ifc.get("peer"), peer_addr=ifc.get("peer_ip"))
        peer = inv["devices"].get(ifc.get("peer") or "", {})
        params["peer_if"] = next((n for n, i in peer.get("interfaces", {}).items()
                                  if i.get("peer") == inst["device"]), None)

    devices = [inst["device"]] + list(inst.get("also", []))
    interfaces = [iface] if iface else []
    if spec["type"] in MISMATCH_TYPES:
        if params.get("peer"):
            devices.append(params["peer"])
            if params.get("peer_if"):
                interfaces.append(params["peer_if"])
        elif params.get("nbr"):  # session BGP : l'autre extrémité est le routeur qui porte l'adresse nbr
            for name, d in inv["devices"].items():
                if any(i["ip"].split("/")[0] == params["nbr"] for i in d["interfaces"].values()):
                    devices.append(name)
    if spec["type"] in NO_INTERFACE_TYPES:
        interfaces = []
    expected = {"category": spec["category"], "type": spec["type"],
                "devices": sorted(set(devices)), "interfaces": sorted(set(interfaces))}
    return FaultInstance(fault_id, index, spec, params, expected)


def _fmt(text: str, params: dict) -> str:
    return text.format(**params)


class FaultInjector:
    def __init__(self, topo: str = "t1", verbose: bool = True):
        self.topo = topo
        self.verbose = verbose

    def log(self, msg: str) -> None:
        if self.verbose:
            print(msg)

    # ---------------------------------------------------------------- opérations
    def _apply(self, op: dict, fi: FaultInstance) -> None:
        p, dev = fi.params, fi.params["device"]
        if "vtysh" in op:
            argv = ["vtysh", "-c", "configure terminal"]
            for line in op["vtysh"]:
                argv += ["-c", _fmt(line, p)]
            r = docker_exec(self.topo, dev, argv)
            if r.returncode != 0 or "% " in r.stdout:
                raise RuntimeError(f"vtysh a échoué sur {dev} : {r.stdout.strip()} {r.stderr.strip()}")
        elif "vtysh_cmd" in op:
            docker_exec(self.topo, dev, ["vtysh", "-c", _fmt(op["vtysh_cmd"], p)])
        elif "exec" in op:
            r = docker_exec(self.topo, dev, ["sh", "-c", _fmt(op["exec"], p)])
            if r.returncode != 0:
                raise RuntimeError(f"commande échouée sur {dev} : {r.stderr.strip()}")
        elif "exec_on" in op:
            node = _fmt(op["exec_on"]["node"], p)
            r = docker_exec(self.topo, node, ["sh", "-c", _fmt(op["exec_on"]["cmd"], p)])
            if r.returncode != 0:
                raise RuntimeError(f"commande échouée sur {node} : {r.stderr.strip()}")
        elif "bg" in op:
            script = f"echo $$ > /tmp/fault.pid; {_fmt(op['bg'], p)}"
            subprocess.run(["docker", "exec", "-d", container(self.topo, dev), "sh", "-c", script], check=True)
        elif "kill_bg" in op:
            docker_exec(self.topo, dev, ["sh", "-c", "[ -f /tmp/fault.pid ] && kill $(cat /tmp/fault.pid); rm -f /tmp/fault.pid"])
        elif "clear_ospf" in op:
            docker_exec(self.topo, dev, ["vtysh", "-c", "clear ip ospf process"])
        else:
            raise ValueError(f"opération inconnue : {op}")

    def _reload(self, node: str) -> None:
        docker_exec(self.topo, node, ["/usr/lib/frr/frr-reload.py", "--reload", "/etc/frr/frr.conf"], timeout=60)

    # ---------------------------------------------------------------- état du réseau
    def snapshot(self) -> dict:
        """Empreinte de l'état observable : voisinages, sessions, joignabilité, chemin H1->H2."""
        inv = inventory(self.topo)
        hosts = [h for h, d in inv["devices"].items() if d["kind"] == "host"]
        reach = {}
        for src in hosts:
            for dst in hosts:
                if src != dst:
                    ip = next(iter(inv["devices"][dst]["interfaces"].values()))["ip"].split("/")[0]
                    reach[f"{src}->{dst}"] = docker_exec(self.topo, src, ["ping", "-c", "2", "-W", "1", ip]).returncode == 0
        def trace(src: str, dst: str) -> list[str]:
            ip = next(iter(inv["devices"][dst]["interfaces"].values()))["ip"].split("/")[0]
            out = docker_exec(self.topo, src, ["traceroute", "-n", "-m", "10", "-w", "1", "-q", "1", ip], timeout=30).stdout
            return [ln.split()[1] for ln in out.splitlines()[1:] if len(ln.split()) > 1]

        path = trace(hosts[0], hosts[1]) if len(hosts) >= 2 else []
        rpath = trace(hosts[1], hosts[0]) if len(hosts) >= 2 else []
        return {"ospf": {k: list(v) for k, v in ospf_status(self.topo).items()},
                "bgp": {k: list(v) for k, v in bgp_status(self.topo).items()},
                "reach": reach, "path": path, "rpath": rpath}

    def baseline(self, refresh: bool = False) -> dict:
        path = DATA_DIR / f"baseline_{self.topo}.json"
        if path.exists() and not refresh:
            return json.loads(path.read_text())
        if not wait_converged(self.topo, 120):
            raise RuntimeError("laboratoire non convergé : impossible d'établir l'état de référence")
        snap = self.snapshot()
        DATA_DIR.mkdir(exist_ok=True)
        path.write_text(json.dumps(snap, indent=2))
        return snap

    @staticmethod
    def diff(a: dict, b: dict) -> list[str]:
        out = []
        for section in ("ospf", "bgp", "reach"):
            for k in sorted(set(a[section]) | set(b[section])):
                if a[section].get(k) != b[section].get(k):
                    out.append(f"{section}:{k} {a[section].get(k)} -> {b[section].get(k)}")
        if a["path"] != b["path"]:
            out.append(f"chemin H1->H2 {a['path']} -> {b['path']}")
        if a.get("rpath") != b.get("rpath"):
            out.append(f"chemin H2->H1 {a.get('rpath')} -> {b.get('rpath')}")
        return out

    # ---------------------------------------------------------------- cycle de vie
    def inject(self, fault_id: str, index: int, wait: bool = True, timeout: float = 75.0) -> FaultInstance:
        fi = resolve(fault_id, index, self.topo)
        base = self.baseline()
        self.log(f"[inject] {fi.scenario_id} — {fi.spec['title']} sur {fi.params['device']}"
                 + (f" {fi.params['iface']}" if fi.params.get("iface") else ""))
        for op in fi.spec["inject"]:
            self._apply(op, fi)
        if wait:
            changes = self.wait_effect(base, timeout)
            self.log("[inject] effet observé : " + ("; ".join(changes[:4]) if changes else "AUCUN (panne silencieuse)"))
            fi.expected["observed_effect"] = changes
        self._save_current(fi)
        return fi

    def wait_effect(self, base: dict, timeout: float) -> list[str]:
        deadline = time.time() + timeout
        while True:
            changes = self.diff(base, self.snapshot())
            if changes or time.time() > deadline:
                return changes
            time.sleep(3)

    def restore(self, fault_id: str, index: int, timeout: float = 120.0) -> bool:
        fi = resolve(fault_id, index, self.topo)
        self.log(f"[restore] {fi.scenario_id}")
        for op in fi.spec["restore"]:
            try:
                self._apply(op, fi)
            except RuntimeError as exc:  # la panne peut déjà être partiellement levée
                self.log(f"[restore] avertissement : {exc}")
        nodes = {fi.params["device"], *fi.spec["instances"][index - 1].get("also", [])}
        if (fi.params.get("peer") or "").startswith("r"):
            nodes.add(fi.params["peer"])
        for node in sorted(nodes):
            self._reload(node)
        ok = wait_converged(self.topo, timeout)
        changes = self.diff(self.baseline(), self.snapshot()) if ok else ["non convergé"]
        ok = ok and not [c for c in changes if not c.startswith("chemin")]
        self.log("[restore] état initial retrouvé" if ok else f"[restore] ÉCHEC : {changes[:4]}")
        (DATA_DIR / "current_fault.json").unlink(missing_ok=True)
        return ok

    def _save_current(self, fi: FaultInstance) -> None:
        DATA_DIR.mkdir(exist_ok=True)
        (DATA_DIR / "current_fault.json").write_text(json.dumps(
            {"fault_id": fi.fault_id, "index": fi.index, "expected": fi.expected}, indent=2))


class GroundTruthVerifier:
    """Compare la cause racine d'un diagnostic structuré à la cause attendue (oracle)."""

    @staticmethod
    def is_correct(root_cause: dict | None, expected: dict) -> dict:
        rc = root_cause or {}
        cat_ok = rc.get("category") == expected["category"]
        type_ok = rc.get("type") == expected["type"]
        dev_ok = rc.get("device") in expected["devices"]
        if expected["interfaces"]:
            if_ok = rc.get("interface") in expected["interfaces"]
        else:
            if_ok = True
        return {"correct": cat_ok and type_ok and dev_ok and if_ok,
                "category_ok": cat_ok, "type_ok": type_ok, "device_ok": dev_ok, "interface_ok": if_ok}


def fault_types() -> list[tuple[str, str]]:
    """Liste (catégorie, type) proposée au LLM et à la méthode classique."""
    return sorted({(f["category"], f["type"]) for f in load_catalog().values()})


def shell_quote(s: str) -> str:
    return shlex.quote(s)
