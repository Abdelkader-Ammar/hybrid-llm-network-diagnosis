"""Supervision du banc : fenêtre de journaux depuis l'injection et alerte générée à partir de l'état observé."""
from __future__ import annotations

from lab.common import LAB_DIR, inventory


def log_offsets(topo: str = "t1") -> dict[str, int]:
    out = {}
    for r, d in inventory(topo)["devices"].items():
        if d["kind"] == "router":
            p = LAB_DIR / "logs" / topo / r / "frr.log"
            out[r] = len(p.read_text(errors="replace").splitlines()) if p.exists() else 0
    return out


def log_window(offsets: dict[str, int] | None, topo: str = "t1", max_lines: int = 40) -> dict[str, list[str]]:
    """Lignes de journal apparues depuis les décalages donnés (ou les dernières lignes si None)."""
    out = {}
    for r, d in inventory(topo)["devices"].items():
        if d["kind"] != "router":
            continue
        p = LAB_DIR / "logs" / topo / r / "frr.log"
        lines = p.read_text(errors="replace").splitlines() if p.exists() else []
        new = lines[offsets.get(r, 0):] if offsets else lines[-max_lines:]
        if new:
            out[r] = new[-max_lines:]
    return out


def make_alert(snapshot: dict, baseline: dict) -> str:
    """Alerte de supervision (type NMS) déduite de l'écart entre l'état courant et l'état de référence."""
    parts = []
    for k, ok in snapshot["reach"].items():
        if not ok and baseline["reach"].get(k):
            src, dst = k.split("->")
            parts.append(f"{dst.upper()} unreachable from {src.upper()} (ping 100% loss)")
    for r, (f, e) in snapshot["ospf"].items():
        if f < baseline["ospf"].get(r, [f, e])[0]:
            parts.append(f"OSPF neighbor count dropped on {r.upper()} ({f}/{e} Full)")
    for r, (u, e) in snapshot["bgp"].items():
        if u < baseline["bgp"].get(r, [u, e])[0]:
            parts.append(f"BGP session down on {r.upper()} ({u}/{e} Established)")
    if snapshot["path"] != baseline["path"] and not parts:
        parts.append("Path change detected for H1->H2 traffic (latency/route anomaly)")
    if snapshot.get("rpath") != baseline.get("rpath") and not parts:
        parts.append("Path change detected for H2->H1 traffic (latency/route anomaly)")
    return "; ".join(parts) if parts else "Intermittent connectivity complaints between H1 and H2"
