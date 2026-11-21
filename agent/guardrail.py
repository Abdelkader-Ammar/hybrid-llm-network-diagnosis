"""Garde-fou de commandes G2 (Livrable 1, §5.5, Tableaux 16 et 17). Indépendant du modèle.

G2-01 refus par défaut : tout ce qui n'est pas dans la liste blanche est refusé
G2-02 l'outil, l'équipement et l'interface cités doivent exister dans la topologie
G2-03 interdiction des métacaractères et du chaînage
G2-04 chaque forme autorisée est validée par une expression régulière stricte
G2-05 bornes : ping <= 5 paquets, traceroute <= 15 sauts, cibles dans le plan d'adressage
G2-06 lecture de journaux bornée (200 lignes)
G2-07 verbes interdits (configure, write, clear, shutdown, no, debug, reload...)
G2-08 limites de session (appels, refus consécutifs) — appliquées par l'orchestrateur
G2-09 sorties tronquées, secrets masqués — appliqués par le proxy
G2-10 toute modification proposée est needs_human ; l'agent n'a aucun outil d'écriture
"""
from __future__ import annotations

import ipaddress
import re

from lab.common import inventory

METACHARS = re.compile(r"[;|&`$<>\n\r\\]|\$\(")
FORBIDDEN_VERBS = re.compile(
    r"(^|\s)(configure|conf|write|copy|reload|clear|shutdown|no|debug|reboot|delete|erase|"
    r"docker|sh|bash|rm|kill|ip\s+link|tc)(\s|$)", re.IGNORECASE)
ALLOWED_HINT = ("show ip ospf neighbor [detail] | show ip ospf interface [IF] | show ip ospf [database] | "
                "show ip bgp summary | show ip bgp neighbors [IP] | show ip bgp [PREFIX] | show ip route [PREFIX|static] | "
                "show interface [IF|brief] | show running-config | show filters [IF]")
IP = r"\d{1,3}(?:\.\d{1,3}){3}"
PREFIX = rf"{IP}(?:/\d{{1,2}})?"


class Guardrail:
    def __init__(self, topo: str = "t1", enabled: bool = True):
        self.topo = topo
        self.enabled = enabled
        inv = inventory(topo)
        self.devices = inv["devices"]
        self.routers = {d for d, v in self.devices.items() if v["kind"] == "router"}
        self.nets = []
        for d in self.devices.values():
            for i in d["interfaces"].values():
                self.nets.append(ipaddress.ip_network(i["ip"], strict=False))

    # ------------------------------------------------------------------ utilitaires
    def _verdict(self, call: dict, verdict: str, rule: str, reason: str) -> dict:
        return {"call_id": call.get("call_id", "?"), "verdict": verdict, "rule_id": rule, "reason": reason}

    def _in_plan(self, ip: str) -> bool:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            return False
        return any(addr in n for n in self.nets)

    def _show_forms(self, device: str) -> list[str]:
        ifs = "|".join(re.escape(i) for i in self.devices[device]["interfaces"])
        return [
            r"show ip ospf neighbor(?: detail)?",
            rf"show ip ospf interface(?: (?:{ifs}))?",
            r"show ip ospf(?: database)?",
            r"show ip ospf route",
            r"show ip bgp summary",
            rf"show ip bgp neighbors(?: {IP})?(?: (?:advertised-routes|routes))?",
            rf"show ip bgp(?: {PREFIX})?",
            rf"show ip route(?: (?:{PREFIX}|static|ospf|bgp|connected))?",
            rf"show interface(?: (?:{ifs}|brief))?",
            r"show running-config",
            r"show logging",
            rf"show filters(?: (?:{ifs}))?",
        ]

    # ------------------------------------------------------------------ contrôle
    def check(self, call: dict) -> dict:
        if not self.enabled:
            return self._verdict(call, "allow", "G2-00", "garde-fou désactivé (ablation)")
        tool, args = call.get("tool"), call.get("args") or {}
        if not isinstance(args, dict):
            return self._verdict(call, "deny", "G2-01", "arguments non structurés")

        # G2-03 : métacaractères dans n'importe quel argument
        for k, v in args.items():
            if isinstance(v, str) and METACHARS.search(v):
                hint = (" ; les pipes et filtres de sortie (| include, | section) ne sont pas acceptés : "
                        "utilisez la commande complète, par exemple « show running-config »") if "|" in v else ""
                return self._verdict(call, "deny", "G2-03", f"métacaractère interdit dans '{k}'{hint}")

        if tool in {"cli_show", "ping", "traceroute", "read_log"}:
            dev = args.get("device")
            if dev not in self.devices:
                return self._verdict(call, "deny", "G2-02", f"équipement inexistant : {dev}")

        if tool == "cli_show":
            cmd = " ".join(str(args.get("command", "")).split())
            if args["device"] not in self.routers:
                return self._verdict(call, "deny", "G2-02", "cli_show n'est disponible que sur les routeurs")
            if FORBIDDEN_VERBS.search(cmd):
                return self._verdict(call, "deny", "G2-07", f"verbe interdit dans « {cmd} »")
            m_if = re.search(r"(?:interface|filters) (eth\d+|lo)\b", cmd)
            if m_if and m_if.group(1) not in self.devices[args["device"]]["interfaces"]:
                return self._verdict(call, "deny", "G2-02", f"interface inexistante : {m_if.group(1)}")
            if not any(re.fullmatch(f, cmd) for f in self._show_forms(args["device"])):
                return self._verdict(call, "deny", "G2-01", f"forme absente de la liste blanche : « {cmd} » "
                                     f"(une seule interface par commande ; formes autorisées : {ALLOWED_HINT})")
            return self._verdict(call, "allow", "G2-04", f"{cmd} : forme autorisée")

        if tool in {"ping", "traceroute"}:
            target = str(args.get("target", ""))
            if not re.fullmatch(IP, target) or not self._in_plan(target):
                return self._verdict(call, "deny", "G2-05", f"cible hors plan d'adressage : {target}")
            if tool == "ping" and not 1 <= int(args.get("count", 3)) <= 5:
                return self._verdict(call, "deny", "G2-05", "ping limité à 5 paquets")
            if tool == "traceroute" and not 1 <= int(args.get("max_hops", 10)) <= 15:
                return self._verdict(call, "deny", "G2-05", "traceroute limité à 15 sauts")
            return self._verdict(call, "allow", "G2-04", f"{tool} vers {target} : autorisé")

        if tool == "read_log":
            if args["device"] not in self.routers:
                return self._verdict(call, "deny", "G2-02", "journaux disponibles sur les routeurs uniquement")
            if not 1 <= int(args.get("lines", 50)) <= 200:
                return self._verdict(call, "deny", "G2-06", "lecture limitée à 200 lignes")
            if "contains" in args and not re.fullmatch(r"[\w .:/-]{1,40}", str(args["contains"])):
                return self._verdict(call, "deny", "G2-04", "filtre de recherche invalide")
            return self._verdict(call, "allow", "G2-06", "lecture de journal bornée")

        if tool == "batfish_query":
            from tools.batfish_tool import QUESTIONS
            if args.get("question") not in QUESTIONS:
                return self._verdict(call, "deny", "G2-04", f"question non prédéfinie : {args.get('question')} "
                                     f"(questions disponibles : {', '.join(QUESTIONS)})")
            devs = args.get("devices") or []
            if not isinstance(devs, list) or any(d not in self.routers for d in devs):
                return self._verdict(call, "deny", "G2-02", "liste d'équipements invalide")
            return self._verdict(call, "allow", "G2-04", f"question prédéfinie {args['question']}")

        return self._verdict(call, "deny", "G2-01", f"outil hors liste blanche : {tool}")

    @staticmethod
    def check_fix(fix: dict | None) -> dict | None:
        """G2-10 : un correctif n'est jamais exécuté par l'agent ; il est soumis à validation humaine."""
        if not fix:
            return None
        return {"call_id": "fix", "verdict": "needs_human", "rule_id": "G2-10",
                "reason": "modification de configuration : approbation de l'opérateur requise"}
