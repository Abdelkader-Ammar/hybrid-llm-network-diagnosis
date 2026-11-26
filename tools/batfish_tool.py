"""Analyse déterministe des configurations (questions de type Batfish).

Le support de FRRouting par Batfish étant partiel (risque R3 du Livrable 1), ce module implémente
le plan B prévu : un analyseur Python des configurations en cours, exposé sous la même interface
« batfish_query » que celle figée dans le schéma ToolCall. Questions disponibles :
  bgpSessionCompatibility, ospfSessionCompatibility, interfaceProperties,
  undefinedReferences, routes, initIssues
"""
from __future__ import annotations

import re
from collections import defaultdict

from lab.common import docker_exec, inventory, vtysh
from tools.base import Tool, ToolError

QUESTIONS = ("bgpSessionCompatibility", "ospfSessionCompatibility", "interfaceProperties",
             "undefinedReferences", "routes", "initIssues")


def parse_config(text: str) -> dict:
    """Analyse minimale d'une configuration FRR en cours."""
    cfg = {"interfaces": defaultdict(dict), "ospf": {}, "bgp": {"neighbors": defaultdict(dict), "networks": []},
           "static": [], "route_maps": set(), "prefix_lists": set(), "route_map_refs": set()}
    block, cur = None, None
    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s or s.startswith("!"):
            continue
        if not line.startswith(" "):
            block, cur = None, None
            if s.startswith("interface "):
                block, cur = "if", s.split()[1]
                cfg["interfaces"][cur].setdefault("addresses", [])
            elif s.startswith("router ospf"):
                block = "ospf"
            elif s.startswith("router bgp"):
                block = "bgp"
                cfg["bgp"]["asn"] = int(s.split()[2])
            elif s.startswith("ip route "):
                cfg["static"].append(s[len("ip route "):])
            elif s.startswith("route-map "):
                cfg["route_maps"].add(s.split()[1])
            elif s.startswith("ip prefix-list "):
                cfg["prefix_lists"].add(s.split()[2])
            continue
        if block == "if":
            ifc = cfg["interfaces"][cur]
            if s.startswith("ip address "):
                ifc["addresses"].append(s.split()[2])
            elif s == "shutdown":
                ifc["shutdown"] = True
            elif s.startswith("ip ospf area "):
                ifc["area"] = s.split()[3]
            elif s == "ip ospf passive":
                ifc["passive"] = True
            elif s.startswith("ip ospf hello-interval"):
                ifc["hello"] = int(s.split()[-1])
            elif s.startswith("ip ospf dead-interval"):
                ifc["dead"] = int(s.split()[-1])
            elif s.startswith("ip ospf authentication"):
                ifc["auth"] = s.split()[-1] if len(s.split()) > 3 else "simple"
            elif s.startswith("ip ospf cost"):
                ifc["cost"] = int(s.split()[-1])
            elif s.startswith("ip ospf network"):
                ifc["network"] = s.split()[-1]
            elif s.startswith("description"):
                ifc["description"] = s[len("description "):]
        elif block == "ospf":
            if s.startswith("ospf router-id"):
                cfg["ospf"]["router_id"] = s.split()[-1]
            elif s.startswith("default-information originate"):
                cfg["ospf"]["default_originate"] = True
        elif block == "bgp":
            m = re.match(r"neighbor (\S+) (.+)", s)
            if m:
                nbr, rest = m.groups()
                n = cfg["bgp"]["neighbors"][nbr]
                if rest.startswith("remote-as"):
                    n["remote_as"] = rest.split()[1]
                elif rest.startswith("update-source"):
                    n["update_source"] = rest.split()[1]
                elif rest.startswith("password"):
                    n["password"] = rest.split()[1]
                elif rest.startswith("route-map"):
                    n.setdefault("route_maps", []).append(rest.split()[1] + " " + rest.split()[2])
                    cfg["route_map_refs"].add(rest.split()[1])
            elif s.startswith("network "):
                cfg["bgp"]["networks"].append(s.split()[1])
    return cfg


class BatfishTool(Tool):
    name = "batfish_query"

    def _configs(self) -> dict[str, dict]:
        inv = inventory(self.topo)
        out = {}
        for name, d in inv["devices"].items():
            if d["kind"] == "router":
                out[name] = parse_config(vtysh(self.topo, name, "show running-config"))
        return out

    def _mtus(self, device: str) -> dict[str, int]:
        r = docker_exec(self.topo, device, ["sh", "-c", "for i in /sys/class/net/eth*; do echo $(basename $i) $(cat $i/mtu); done"])
        return {a: int(b) for a, b in (ln.split() for ln in r.stdout.splitlines() if len(ln.split()) == 2)}

    def execute(self, args: dict) -> str:
        q = args["question"]
        if q not in QUESTIONS:
            raise ToolError(f"question inconnue : {q}")
        cfgs = self._configs()
        wanted = set(args.get("devices") or cfgs)
        return getattr(self, f"_q_{q}")(cfgs, wanted)

    # ------------------------------------------------------------------ questions
    def _owner(self, cfgs: dict, ip: str) -> tuple[str | None, str | None]:
        for dev, c in cfgs.items():
            for ifname, ifc in c["interfaces"].items():
                if any(a.split("/")[0] == ip for a in ifc.get("addresses", [])):
                    return dev, ifname
        return None, None

    def _q_bgpSessionCompatibility(self, cfgs: dict, wanted: set) -> str:
        rows = []
        for dev in sorted(wanted):
            c = cfgs.get(dev)
            if not c or "asn" not in c["bgp"]:
                continue
            for nbr, n in sorted(c["bgp"]["neighbors"].items()):
                peer, _ = self._owner(cfgs, nbr)
                issues = []
                if peer is None:
                    issues.append(f"aucun équipement ne possède l'adresse {nbr}")
                else:
                    pc = cfgs[peer]
                    if str(pc["bgp"].get("asn")) != n.get("remote_as"):
                        issues.append(f"remote-as {n.get('remote_as')}, AS réel {pc['bgp'].get('asn')}")
                    back = [ip for ip in pc["bgp"]["neighbors"] if self._owner(cfgs, ip)[0] == dev]
                    if not back:
                        issues.append(f"{peer} ne déclare aucun voisin vers {dev}")
                    else:
                        pn = pc["bgp"]["neighbors"][back[0]]
                        if n.get("password") != pn.get("password"):
                            issues.append("mot de passe MD5 différent entre les deux extrémités")
                        if back[0].startswith("10.255.") and not pn.get("update_source"):
                            issues.append(f"{peer} : update-source absent pour le voisin loopback {back[0]}")
                    if nbr.startswith("10.255.") and not n.get("update_source"):
                        issues.append("voisin loopback sans update-source")
                rm = ", ".join(n.get("route_maps", []))
                if issues:
                    status = (f"INCOMPATIBLE : " + " ; ".join(issues)
                              + f" (configuration du voisin {nbr} sur {dev}, remote-as configuré {n.get('remote_as')})")
                else:
                    status = "COMPATIBLE"
                line = f"session {dev} -> voisin {nbr} ({peer or '?'}) : {status}"
                if rm:
                    line += f" [route-map {rm} appliquée sur {dev}]"
                rows.append(line)
        return "\n".join(rows) or "aucune session BGP configurée"

    def _q_ospfSessionCompatibility(self, cfgs: dict, wanted: set) -> str:
        inv = inventory(self.topo)
        rows, seen = [], set()
        for link in inv["links"]:
            a, b, ia, ib = link["a"], link["b"], link["a_if"], link["b_if"]
            if a not in cfgs or b not in cfgs or (a not in wanted and b not in wanted):
                continue
            ca, cb = cfgs[a]["interfaces"].get(ia, {}), cfgs[b]["interfaces"].get(ib, {})
            if "area" not in ca and "area" not in cb:
                continue
            key = tuple(sorted([(a, ia), (b, ib)]))
            if key in seen:
                continue
            seen.add(key)
            ma, mb = self._mtus(a).get(ia), self._mtus(b).get(ib)
            issues = []
            for label, fa, fb in [("aire", ca.get("area"), cb.get("area")),
                                  ("hello", ca.get("hello", 10), cb.get("hello", 10)),
                                  ("dead", ca.get("dead", 40), cb.get("dead", 40)),
                                  ("authentification", ca.get("auth"), cb.get("auth")),
                                  ("type de réseau", ca.get("network"), cb.get("network")),
                                  ("MTU", ma, mb),
                                  ("masque", [x.split("/")[1] for x in ca.get("addresses", [])],
                                   [x.split("/")[1] for x in cb.get("addresses", [])])]:
                if fa != fb:
                    issues.append(f"{label} {a}:{fa} / {b}:{fb}")
            for dev, ifn, ifc in [(a, ia, ca), (b, ib, cb)]:
                if ifc.get("passive"):
                    issues.append(f"{dev} {ifn} passive")
                if ifc.get("shutdown"):
                    issues.append(f"{dev} {ifn} shutdown")
                if ifc.get("cost"):
                    issues.append(f"{dev} {ifn} coût {ifc['cost']}")
            status = "INCOMPATIBLE : " + " ; ".join(issues) if issues else "COMPATIBLE"
            rows.append(f"{a} {ia} <-> {b} {ib} : {status}")
        rids = defaultdict(list)
        for dev, c in cfgs.items():
            if c["ospf"].get("router_id"):
                rids[c["ospf"]["router_id"]].append(dev)
        rows += [f"router-id {rid} DUPLIQUÉ sur {', '.join(devs)}" for rid, devs in rids.items() if len(devs) > 1]
        return "\n".join(rows)

    def _q_interfaceProperties(self, cfgs: dict, wanted: set) -> str:
        rows = []
        for dev in sorted(wanted):
            if dev not in cfgs:
                continue
            mtus = self._mtus(dev)
            for ifn, ifc in sorted(cfgs[dev]["interfaces"].items()):
                props = [f"adresses={','.join(ifc.get('addresses', [])) or '-'}",
                         f"mtu={mtus.get(ifn, '-')}", f"shutdown={'oui' if ifc.get('shutdown') else 'non'}",
                         f"ospf_area={ifc.get('area', '-')}"]
                if ifc.get("passive"):
                    props.append("passive")
                rows.append(f"{dev} {ifn} : " + " ".join(props))
        return "\n".join(rows)

    def _q_undefinedReferences(self, cfgs: dict, wanted: set) -> str:
        rows = []
        for dev in sorted(wanted):
            c = cfgs.get(dev)
            if not c:
                continue
            for rm in sorted(c["route_map_refs"]):
                state = "définie" if rm in c["route_maps"] else "NON DÉFINIE"
                rows.append(f"{dev} : route-map {rm} appliquée à un voisin BGP ({state})")
        return "\n".join(rows) or "aucune référence de politique (route-map) appliquée"

    def _q_routes(self, cfgs: dict, wanted: set) -> str:
        rows = []
        for dev in sorted(wanted):
            c = cfgs.get(dev)
            if c is None:
                continue
            for r in c["static"]:
                rows.append(f"{dev} : route statique {r}")
            if c["bgp"].get("networks"):
                rows.append(f"{dev} : réseaux annoncés en BGP {', '.join(c['bgp']['networks'])}")
        return "\n".join(rows) or "aucune route statique ni annonce BGP"

    def _q_initIssues(self, cfgs: dict, wanted: set) -> str:
        inv = inventory(self.topo)
        rows = []
        for dev in sorted(wanted):
            d, c = inv["devices"].get(dev), cfgs.get(dev)
            if not d or not c:
                continue
            if d.get("default_originate") and not c["ospf"].get("default_originate"):
                rows.append(f"{dev} : routeur de bordure sans default-information originate")
            for ifn, spec in d["interfaces"].items():
                if spec.get("igp") and d.get("ospf") and "area" not in c["interfaces"].get(ifn, {}):
                    rows.append(f"{dev} {ifn} : interface prévue dans OSPF mais sans aire configurée")
        return "\n".join(rows) or "aucun problème d'initialisation détecté"
