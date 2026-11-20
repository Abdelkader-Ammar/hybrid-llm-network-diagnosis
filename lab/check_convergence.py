"""Vérifie que le laboratoire a convergé : adjacences OSPF, sessions BGP et ping de bout en bout.

Usage : python -m lab.check_convergence [--topo t1] [--timeout 120]
Code de retour 0 si convergé, 1 sinon.
"""
from __future__ import annotations

import argparse
import sys
import time

from lab.common import docker_exec, inventory, vtysh_json


def ospf_status(topo: str) -> dict[str, tuple[int, int]]:
    """Pour chaque routeur OSPF : (voisins Full, voisins attendus)."""
    inv = inventory(topo)
    res = {}
    for name, d in inv["devices"].items():
        if d["kind"] != "router" or not d["ospf"]:
            continue
        expected = sum(1 for i in d["interfaces"].values() if i.get("igp") and not i.get("passive"))
        data = vtysh_json(topo, name, "show ip ospf neighbor").get("neighbors", {})
        full = sum(1 for nbrs in data.values() for n in nbrs
                   if "Full" in str(n.get("nbrState", n.get("converged", ""))))
        res[name] = (full, expected)
    return res


def bgp_status(topo: str) -> dict[str, tuple[int, int]]:
    """Pour chaque routeur BGP : (sessions Established, sessions configurées)."""
    inv = inventory(topo)
    routers = {s["a"] for s in inv["bgp_sessions"]} | {s["b"] for s in inv["bgp_sessions"]}
    res = {}
    for name in sorted(routers):
        peers = vtysh_json(topo, name, "show ip bgp summary").get("ipv4Unicast", {}).get("peers", {})
        expected = sum(1 for s in inv["bgp_sessions"] if name in (s["a"], s["b"]))
        res[name] = (sum(1 for p in peers.values() if p.get("state") == "Established"), expected)
    return res


def end_to_end(topo: str) -> list[tuple[str, str, bool]]:
    inv = inventory(topo)
    hosts = [h for h, d in inv["devices"].items() if d["kind"] == "host"]
    out = []
    for src in hosts:
        for dst in hosts:
            if src == dst:
                continue
            ip = next(iter(inv["devices"][dst]["interfaces"].values()))["ip"].split("/")[0]
            ok = docker_exec(topo, src, ["ping", "-c", "2", "-W", "1", ip]).returncode == 0
            out.append((src, dst, ok))
    return out


def wait_converged(topo: str = "t1", timeout: float = 120.0, verbose: bool = False) -> bool:
    deadline = time.time() + timeout
    while True:
        ospf, bgp = ospf_status(topo), bgp_status(topo)
        igp_ok = all(f == e for f, e in ospf.values())
        bgp_ok = all(u == e for u, e in bgp.values())
        pings = end_to_end(topo) if igp_ok and bgp_ok else []
        if igp_ok and bgp_ok and pings and all(ok for *_, ok in pings):
            if verbose:
                print(f"{topo.upper()} convergée — " + ", ".join(f"ping {s.upper()} -> {d.upper()} OK" for s, d, _ in pings))
            return True
        if time.time() > deadline:
            if verbose:
                print(f"{topo.upper()} NON convergée après {timeout:.0f} s")
                for r, (f, e) in ospf.items():
                    if f != e:
                        print(f"  OSPF {r}: {f}/{e} voisins Full")
                for r, (u, e) in bgp.items():
                    if u != e:
                        print(f"  BGP  {r}: {u}/{e} sessions Established")
                for s, d, ok in pings:
                    if not ok:
                        print(f"  ping {s} -> {d} en échec")
            return False
        time.sleep(3)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--topo", default="t1")
    ap.add_argument("--timeout", type=float, default=120.0)
    args = ap.parse_args()
    return 0 if wait_converged(args.topo, args.timeout, verbose=True) else 1


if __name__ == "__main__":
    sys.exit(main())
