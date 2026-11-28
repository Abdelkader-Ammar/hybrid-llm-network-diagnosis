"""Vérificateur de preuves (Livrable 1, §5.9) : contrôle déterministe du diagnostic final.

Pour chaque affirmation, on extrait les entités factuelles (équipement, interface, adresse IP, état de
protocole, valeurs numériques) et on vérifie qu'elles figurent dans les preuves citées (sortie ou arguments
de la commande). Une affirmation est étayée si toutes ses entités sont retrouvées ; le diagnostic est vérifié
si toutes les affirmations le sont et si au moins une preuve citée mentionne l'équipement de la cause racine.
"""
from __future__ import annotations

import re

from agent.evidence import EvidenceStore
from lab.common import inventory

STATES = ["full", "down", "init", "exstart", "exchange", "loading", "2-way", "active", "idle", "connect",
          "established", "opensent", "openconfirm", "unreachable", "timeout", "deny", "drop", "passive",
          "shutdown", "incompatible", "null0", "blackhole", "ttl"]
# Un état générique est étayé par l'un de ses équivalents protocolaires (ex. « down » <- Idle/Active/Connect).
SYNONYMS = {"down": ["down", "idle", "active", "connect", "init", "exstart", "inactive", "deleted", "0/"],
            "incompatible": ["incompatible", "mismatch", "différent", "dupliqué"],
            "unreachable": ["unreachable", "100% packet loss", "100 % packet loss", "* * *", "!h", "!n"],
            "timeout": ["timeout", "délai dépassé", "100% packet loss"],
            "blackhole": ["blackhole", "null0"], "null0": ["null0", "blackhole"]}
RX_DEVICE = re.compile(r"\b([rh]\d{1,2})\b", re.IGNORECASE)
RX_IFACE = re.compile(r"\b(eth\d+|lo)\b")
RX_IP = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?\b")
RX_NUM = re.compile(r"(?<![\w./-])(\d{2,6})(?![\w./-])")


def entities(text: str) -> dict[str, set[str]]:
    low = text.lower()
    ips = set(RX_IP.findall(text))
    no_ip = RX_IP.sub(" ", text)
    return {"device": {d.lower() for d in RX_DEVICE.findall(text)},
            "iface": set(RX_IFACE.findall(no_ip)),
            "ip": ips,
            "state": {s for s in STATES if re.search(rf"\b{re.escape(s)}\b", low)},
            "number": {n for n in RX_NUM.findall(no_ip) if not 1990 <= int(n) <= 2100}}


class ClaimVerifier:
    def __init__(self, topo: str = "t1"):
        self.devices = set(inventory(topo)["devices"])

    def _haystack(self, ev: dict) -> str:
        args = " ".join(str(v) for v in ev["args"].values())
        return f"{args}\n{ev['output']}".lower()

    def verify(self, diagnosis: dict, store: EvidenceStore) -> dict:
        claims = diagnosis.get("claims") or []
        results, unsupported, phantom = [], 0, 0
        for c in claims:
            evs = [store.get(e) for e in c.get("evidence_ids", [])]
            evs = [e for e in evs if e]
            hay = "\n".join(self._haystack(e) for e in evs)
            ents = entities(c.get("text", ""))
            missing = []
            for kind, vals in ents.items():
                for v in vals:
                    needle = v.lower().split("/")[0] if kind == "ip" else v.lower()
                    options = SYNONYMS.get(needle, [needle]) if kind == "state" else [needle]
                    if not any(o in hay for o in options):
                        missing.append(f"{kind}:{v}")
            phantom += sum(1 for d in ents["device"] if d not in self.devices)
            ok = bool(evs) and not missing
            unsupported += 0 if ok else 1
            results.append({"text": c.get("text", ""), "supported": ok,
                            "missing": missing if evs else ["aucune preuve citée valide"]})
            c["supported"] = ok
        rc = diagnosis.get("root_cause") or {}
        dev = (rc.get("device") or "").lower()
        cited = [store.get(e) for c in claims for e in c.get("evidence_ids", []) if store.get(e)]
        root_supported = bool(dev) and any(dev in self._haystack(e) for e in cited)
        if dev and dev not in self.devices:
            phantom += 1
        verified = bool(claims) and unsupported == 0 and root_supported
        return {"verified": verified, "claims": results, "n_claims": len(claims), "n_unsupported": unsupported,
                "root_supported": root_supported, "phantom_entities": phantom,
                "hallucination_rate": (unsupported / len(claims)) if claims else 1.0}
