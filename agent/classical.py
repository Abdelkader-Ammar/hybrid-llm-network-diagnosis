"""Méthode classique de référence (bras B) et repli de l'agent : arbre de règles déterministe
utilisant exactement les mêmes outils que l'agent, via le même garde-fou et le même proxy.

Ordre des règles (du plus spécifique au plus général) :
  1. compatibilité des sessions OSPF (aire, timers, authentification, MTU, masque, passive, shutdown, coût, router-id)
  2. compatibilité des sessions BGP (remote-as, adresse du voisin, MD5, update-source, route-map)
  3. problèmes d'initialisation (route par défaut de bordure, interface sans aire OSPF)
  4. routes statiques (trou noir Null0, boucle)
  5. filtres de paquets sur les interfaces (ACL)
  6. état des liens (porteuse absente, oscillation dans les journaux)
  7. annonces BGP manquantes, adresse dupliquée (traceroute)
"""
from __future__ import annotations

import re
import time

from agent.evidence import EvidenceStore
from agent.guardrail import Guardrail
from agent.input_filter import InputFilter
from lab.common import inventory
from schemas import SCHEMA_VERSION
from tools.proxy import ToolProxy

OSPF_ISSUES = [("aire", "ospf", "area_mismatch"), ("hello", "ospf", "hello_mismatch"), ("dead", "ospf", "hello_mismatch"),
               ("authentification", "ospf", "auth_mismatch"), ("MTU", "ip", "mtu_mismatch"),
               ("masque", "ip", "mask_mismatch"), ("passive", "ospf", "passive_interface"),
               ("shutdown", "link", "interface_shutdown"), ("coût", "ospf", "cost_misconfigured")]
BGP_ISSUES = [("remote-as", "remote_as_incorrect"), ("aucun équipement ne possède", "wrong_neighbor_address"),
              ("ne déclare aucun voisin", "wrong_neighbor_address"), ("mot de passe", "md5_mismatch"),
              ("update-source", "update_source_missing")]


class ClassicalDiagnoser:
    def __init__(self, topo: str = "t1", evidence: EvidenceStore | None = None, run_id: str = "r-0"):
        self.topo = topo
        self.inv = inventory(topo)
        self.evidence = evidence or EvidenceStore()
        self.guardrail = Guardrail(topo)
        self.proxy = ToolProxy(topo, self.evidence, InputFilter(enabled=True))
        self.run_id = run_id
        self.calls = 0
        self.tool_ms = 0

    def _routers(self) -> list[str]:
        return sorted(d for d, v in self.inv["devices"].items() if v["kind"] == "router")

    def _run(self, tool: str, **args) -> tuple[str, str | None]:
        self.calls += 1
        call = {"call_id": f"c-{9000 + self.calls:04d}", "tool": tool, "args": args, "run_id": self.run_id}
        out = self.proxy.run(call, self.guardrail.check(call))
        self.tool_ms += out["duration_ms"]
        return out["output"], out["evidence_id"]

    def _diag(self, category: str, type_: str, device: str, iface: str | None, claims: list[tuple[str, str]],
              fix: list[str] | None = None) -> dict:
        return {"schema_version": SCHEMA_VERSION, "run_id": self.run_id,
                "root_cause": {"category": category, "type": type_, "device": device, "interface": iface},
                "confidence": 0.9 if category != "unknown" else 0.0,
                "claims": [{"text": t, "evidence_ids": [e] if e else []} for t, e in claims],
                "proposed_fix": {"device": device, "commands": fix or [], "requires_human_approval": True}
                if device else None,
                "steps": self.calls, "verified": None, "source": "classical"}

    def diagnose(self, alert: str = "") -> dict:
        t0 = time.time()
        d = self._diagnose()
        d["elapsed_ms"] = int((time.time() - t0) * 1000)
        return d

    def _diagnose(self) -> dict:
        # 1. OSPF
        out, e = self._run("batfish_query", question="ospfSessionCompatibility")
        for line in out.splitlines():
            m = re.match(r"router-id (\S+) DUPLIQUÉ sur (.+)", line)
            if m:
                devs = [x.strip() for x in m.group(2).split(",")]
                dev = next((x for x in devs if self.inv["devices"][x]["loopback"] != m.group(1)), devs[-1])
                return self._diag("ospf", "duplicate_router_id", dev, None, [(line, e)])
        for line in out.splitlines():
            if "INCOMPATIBLE" not in line:
                continue
            m = re.match(r"(\S+) (\S+) <-> (\S+) (\S+) : INCOMPATIBLE : (.+)", line)
            if not m:
                continue
            a, ia, b, ib, issues = m.groups()
            for key, cat, typ in OSPF_ISSUES:
                if key in issues:
                    dev, ifn = a, ia
                    mm = re.search(rf"(\S+) (\S+) {re.escape(key)}", issues)
                    if mm and mm.group(1) in (a, b):
                        dev, ifn = mm.group(1), mm.group(2)
                    return self._diag(cat, typ, dev, ifn, [(line, e)])
        # 2. BGP
        out, e = self._run("batfish_query", question="bgpSessionCompatibility")
        for line in out.splitlines():
            m = re.match(r"session (\S+) -> voisin (\S+) \((\S+)\) : INCOMPATIBLE : (.+)", line)
            if not m:
                continue
            dev, nbr, peer, issues = m.groups()
            for key, typ in BGP_ISSUES:
                if key in issues:
                    if typ == "update_source_missing":
                        mm = re.search(r"(\S+) : update-source absent", issues)
                        dev = mm.group(1) if mm else dev
                    return self._diag("bgp", typ, dev, None, [(line, e)])
        for line in out.splitlines():
            if "[route-map" in line:
                dev = line.split()[1]
                return self._diag("bgp", "inbound_filter", dev, None, [(line, e)])
        # 3. Initialisation
        out, e = self._run("batfish_query", question="initIssues")
        for line in out.splitlines():
            if "default-information" in line:
                return self._diag("routing", "default_route_missing", line.split()[0], None, [(line, e)])
            m = re.match(r"(\S+) (\S+) : interface prévue dans OSPF mais sans aire", line)
            if m:
                return self._diag("routing", "redistribution_missing", m.group(1), m.group(2), [(line, e)])
        # 4. Routes statiques
        out, e = self._run("batfish_query", question="routes")
        statics = [ln for ln in out.splitlines() if "route statique" in ln]
        for ln in statics:
            if "Null0" in ln or "blackhole" in ln:
                return self._diag("routing", "static_blackhole", ln.split()[0], None, [(ln, e)])
        if statics:
            return self._diag("routing", "static_loop", statics[0].split()[0], None, [(statics[0], e)])
        # 5. Filtres de paquets
        for r in self._routers():
            out, e = self._run("cli_show", device=r, command="show filters")
            for blk in re.split(r"(?m)^interface ", out)[1:]:
                ifn, _, body = blk.partition(":")
                if "aucun filtre" in body or not body.strip():
                    continue
                m = re.search(r"match ([0-9a-f]{8})/00ff0000 at 8", body)
                proto = int(m.group(1)[2:4], 16) if m else 1
                typ = "acl_block_service" if proto == 1 else "acl_block_routing"
                return self._diag("acl", typ, r, ifn.strip(),
                                  [(f"filtre en entrée sur {r} {ifn.strip()} (protocole IP {proto})", e)])
        # 6. Liens : porteuse absente / oscillation
        for r in self._routers():
            out, e = self._run("cli_show", device=r, command="show interface brief")
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[0].startswith("eth") and parts[1].lower() == "down":
                    return self._diag("link", "link_down", r, parts[0], [(line, e)])
        for r in self._routers():
            out, e = self._run("read_log", device=r, lines=200)
            downs = re.findall(r"(eth\d+).{0,80}(?:Down|down|-> Down)", out)
            if len(downs) >= 4:
                ifn = max(set(downs), key=downs.count)
                return self._diag("link", "interface_flapping", r, ifn, [(f"{len(downs)} transitions Down sur {r}", e)])
        # 7. Annonces BGP / adresse dupliquée
        # préfixe de chaque hôte, annoncé en BGP par les routeurs listés dans bgp_networks
        for link in self.inv["links"]:
            if self.inv["devices"].get(link["b"], {}).get("kind") != "host":
                continue
            net = link["net"]
            origins = [r for r, nets in self.inv["bgp_networks"].items() if net in nets]
            observers = [r for r in self.inv["bgp_networks"] if r not in origins] or ["r5"]
            for obs in observers[:1]:
                out, e = self._run("cli_show", device=obs, command=f"show ip bgp {net}")
                if "not in table" in out.lower():
                    return self._diag("bgp", "network_not_announced", origins[0], None,
                                      [(f"préfixe {net} absent de la table BGP de {obs}", e)])
        out, e = self._run("traceroute", device="h1", target="10.2.0.2", max_hops=10)
        hops = [ln.split()[1] for ln in out.splitlines()[1:] if len(ln.split()) > 1]
        if hops and hops[-1] == "10.2.0.2" and len(hops) <= 3:
            last_router_hop = hops[-2] if len(hops) >= 2 else None
            for r, v in self.inv["devices"].items():
                if v["kind"] == "router" and any(i["ip"].split("/")[0] == last_router_hop for i in v["interfaces"].values()):
                    return self._diag("ip", "duplicate_ip", r, None, [(f"10.2.0.2 répond depuis {r} : {' '.join(hops)}", e)])
        return self._diag("unknown", "unknown", "", None, [("aucune règle ne s'applique", None)])
