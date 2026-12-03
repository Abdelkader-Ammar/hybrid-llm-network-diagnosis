"""Génère la configuration du laboratoire à partir d'un fichier de topologie.

Sorties (pour une topologie <nom>) :
  lab/<nom>.clab.yml                     fichier Containerlab
  lab/configs/<nom>/<routeur>/frr.conf   configuration FRRouting
  lab/configs/<nom>/<routeur>/daemons    démons FRR activés
  lab/configs/<nom>/inventory.json       équipements, interfaces, adresses (utilisé par G2 et les pannes)

Usage : python -m lab.gen_configs lab/topologies/t1.yaml
"""
from __future__ import annotations

import ipaddress
import json
import sys
from pathlib import Path

import yaml

LAB_DIR = Path(__file__).resolve().parent

DAEMONS = """\
zebra=yes
bgpd=yes
ospfd=yes
staticd=yes
ospf6d=no
ripd=no
ripngd=no
isisd=no
pimd=no
ldpd=no
nhrpd=no
eigrpd=no
babeld=no
sharpd=no
pbrd=no
bfdd=no
fabricd=no
vrrpd=no
pathd=no
vtysh_enable=yes
zebra_options="  -A 127.0.0.1 -s 90000000"
mgmtd_options="  -A 127.0.0.1"
bgpd_options="   -A 127.0.0.1"
ospfd_options="  -A 127.0.0.1"
staticd_options="-A 127.0.0.1"
"""

VTYSH_CONF = "service integrated-vtysh-config\n"


def _hosts_of(net: str) -> tuple[str, str, int]:
    n = ipaddress.ip_network(net)
    h = list(n.hosts())
    return str(h[0]), str(h[1]), n.prefixlen


def build_inventory(topo: dict) -> dict:
    """Attribue les interfaces (eth1, eth2...) et les adresses de chaque lien."""
    counters: dict[str, int] = {}
    devices: dict[str, dict] = {}

    def next_if(node: str) -> str:
        counters[node] = counters.get(node, 0) + 1
        return f"eth{counters[node]}"

    for name, r in topo["routers"].items():
        devices[name] = {"kind": "router", "asn": r["asn"], "loopback": r["loopback"],
                         "ospf": r.get("ospf", False),
                         "default_originate": r.get("default_originate", False),
                         "interfaces": {"lo": {"ip": f"{r['loopback']}/32", "peer": None,
                                               "igp": r.get("ospf", False), "passive": True}}}
    for name in topo.get("hosts", {}):
        devices[name] = {"kind": "host", "interfaces": {}}

    links = []
    for link in topo["links"]:
        a, b = link["a"], link["b"]
        ip_a, ip_b, plen = _hosts_of(link["net"])
        if_a, if_b = next_if(a), next_if(b)
        devices[a]["interfaces"][if_a] = {"ip": f"{ip_a}/{plen}", "peer": b, "peer_ip": ip_b,
                                          "igp": link.get("igp", False), "passive": False}
        devices[b]["interfaces"][if_b] = {"ip": f"{ip_b}/{plen}", "peer": a, "peer_ip": ip_a,
                                          "igp": link.get("igp", False), "passive": False}
        links.append({"a": a, "a_if": if_a, "b": b, "b_if": if_b, "net": link["net"]})

    for hname, h in topo.get("hosts", {}).items():
        r = h["router"]
        ip_r, ip_h, plen = _hosts_of(h["net"])
        if_r = next_if(r)
        if_h = next_if(hname)
        devices[r]["interfaces"][if_r] = {"ip": f"{ip_r}/{plen}", "peer": hname, "peer_ip": ip_h,
                                          "igp": devices[r]["ospf"], "passive": True}
        devices[hname]["interfaces"][if_h] = {"ip": f"{ip_h}/{plen}", "peer": r, "peer_ip": ip_r}
        devices[hname]["gateway"] = ip_r
        links.append({"a": r, "a_if": if_r, "b": hname, "b_if": if_h, "net": h["net"]})

    return {"name": topo["name"], "devices": devices, "links": links,
            "bgp_sessions": topo.get("bgp_sessions", []),
            "bgp_networks": topo.get("bgp_networks", {})}


def _neighbor_addr(inv: dict, local: str, peer: str, via: str) -> str:
    if via == "loopback":
        return inv["devices"][peer]["loopback"]
    for ifc in inv["devices"][local]["interfaces"].values():
        if ifc.get("peer") == peer:
            return ifc["peer_ip"]
    raise ValueError(f"aucun lien direct {local}-{peer}")


def render_frr(inv: dict, name: str) -> str:
    d = inv["devices"][name]
    out = ["frr defaults traditional", f"hostname {name}",
           "log file /var/log/frr/frr.log informational", "log timestamp precision 3",
           "service integrated-vtysh-config", "!"]
    for ifname, ifc in d["interfaces"].items():
        out.append(f"interface {ifname}")
        out.append(f" ip address {ifc['ip']}")
        if ifc.get("peer"):
            out.append(f" description link-to-{ifc['peer']}")
        if d["ospf"] and ifc.get("igp"):
            out.append(" ip ospf area 0")
            if ifc.get("passive"):
                out.append(" ip ospf passive")
            else:
                out.append(" ip ospf network point-to-point")
        out.append("exit")
        out.append("!")
    if d["ospf"]:
        out += ["router ospf", f" ospf router-id {d['loopback']}", " log-adjacency-changes detail"]
        if d["default_originate"]:
            out.append(" default-information originate always")
        out += ["exit", "!"]

    sessions = [s for s in inv["bgp_sessions"] if name in (s["a"], s["b"])]
    if sessions:
        out += [f"router bgp {d['asn']}", f" bgp router-id {d['loopback']}",
                " bgp log-neighbor-changes", " no bgp ebgp-requires-policy"]
        af = [" address-family ipv4 unicast"]
        for s in sessions:
            peer = s["b"] if s["a"] == name else s["a"]
            via = s.get("via", "link")
            addr = _neighbor_addr(inv, name, peer, via)
            out.append(f" neighbor {addr} remote-as {inv['devices'][peer]['asn']}")
            out.append(f" neighbor {addr} description {s['type']}-{peer}")
            if via == "loopback":
                out.append(f" neighbor {addr} update-source lo")
            if s["type"] == "ibgp":
                af.append(f"  neighbor {addr} next-hop-self")
        for net in inv["bgp_networks"].get(name, []):
            af.append(f"  network {net}")
        af.append(" exit-address-family")
        out += af + ["exit", "!"]
    out.append("end")
    return "\n".join(out) + "\n"


def render_clab(topo: dict, inv: dict) -> dict:
    name = topo["name"]
    nodes = {}
    for r in topo["routers"]:
        cfg = f"configs/{name}/{r}"
        # La route par défaut Docker (eth0, gestion) masquerait les routes OSPF/BGP : on la retire.
        nodes[r] = {"kind": "linux", "image": topo["frr_image"],
                    "binds": [f"{cfg}/daemons:/etc/frr/daemons",
                              f"{cfg}/frr.conf:/etc/frr/frr.conf",
                              f"{cfg}/vtysh.conf:/etc/frr/vtysh.conf",
                              f"logs/{name}/{r}:/var/log/frr"],
                    "exec": ["ip route del default"]}
    for h in topo.get("hosts", {}):
        d = inv["devices"][h]
        ifname, ifc = next(iter(d["interfaces"].items()))
        nodes[h] = {"kind": "linux", "image": topo["host_image"],
                    "exec": [f"ip addr add {ifc['ip']} dev {ifname}",
                             f"ip route replace default via {d['gateway']}"]}
    # MTU explicite de 1500 (Ethernet) : Containerlab crée sinon des liens à 9500 octets.
    links = [{"endpoints": [f"{l['a']}:{l['a_if']}", f"{l['b']}:{l['b_if']}"], "mtu": 1500} for l in inv["links"]]
    return {"name": f"projet10-{name}", "topology": {"nodes": nodes, "links": links}}


def generate(topo_path: Path) -> Path:
    topo = yaml.safe_load(topo_path.read_text())
    inv = build_inventory(topo)
    cfg_root = LAB_DIR / "configs" / topo["name"]
    for r in topo["routers"]:
        d = cfg_root / r
        d.mkdir(parents=True, exist_ok=True)
        (d / "frr.conf").write_text(render_frr(inv, r))
        (d / "daemons").write_text(DAEMONS)
        (d / "vtysh.conf").write_text(VTYSH_CONF)
        log_dir = LAB_DIR / "logs" / topo["name"] / r
        log_dir.mkdir(parents=True, exist_ok=True)
        log_dir.chmod(0o777)  # écrit par l'utilisateur "frr" du conteneur
        # FRR crée frr.log en mode 600 sous son propre utilisateur : l'agent, lancé sans sudo,
        # ne pourrait pas le lire. On crée le fichier à l'avance, lisible par tous ; FRR l'ouvre
        # ensuite en ajout sans modifier ses droits.
        log_file = log_dir / "frr.log"
        log_file.touch(exist_ok=True)
        try:
            log_file.chmod(0o666)
        except PermissionError:  # fichier créé par le conteneur lors d'un déploiement antérieur
            print(f"Attention : {log_file} illisible pour l'agent ; exécuter : sudo chmod a+r {log_file}")
    (cfg_root / "inventory.json").write_text(json.dumps(inv, indent=2))
    clab_path = LAB_DIR / f"{topo['name']}.clab.yml"
    clab_path.write_text(yaml.safe_dump(render_clab(topo, inv), sort_keys=False))
    return clab_path


if __name__ == "__main__":
    path = Path(sys.argv[1] if len(sys.argv) > 1 else LAB_DIR / "topologies" / "t1.yaml")
    print(f"Généré : {generate(path)}")
