"""Module de triage (Livrable 1, §5.8) : priorise les symptômes avant l'intervention du LLM.

Entrées : fenêtre de journaux des routeurs depuis l'alerte + état de supervision (voisinages, sessions,
joignabilité, chemins). Modèles : forêt aléatoire pour la famille de panne, Isolation Forest pour signaler
un motif inconnu. Entraînement uniquement sur les scénarios de développement (jeu D).
"""
from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np

from lab.common import LAB_DIR

MODEL_PATH = LAB_DIR.parent / "data" / "triage_model.pkl"
FAMILIES = ["ospf", "bgp", "link", "ip", "acl", "routing"]
KEYWORDS = ["adjchg", "full -> down", "inactivitytimer", "exstart", "exchange", "mtu", "auth", "area", "hello",
            "adjchange", "notification", "bad peer as", "open message error", "hold timer", "connect", "active",
            "md5", "tcp", "route-map", "interface", "link", "down", "up", "router-id", "duplicate", "lsa",
            "nexthop", "withdraw", "bgp", "ospf"]


def features(window: dict) -> np.ndarray:
    logs = "\n".join(l for lines in window.get("logs", {}).values() for l in lines).lower()
    snap, base = window.get("snapshot", {}), window.get("baseline", {})
    kw = [logs.count(k) for k in KEYWORDS]
    ospf_def = sum(e - f for f, e in snap.get("ospf", {}).values())
    bgp_def = sum(e - u for u, e in snap.get("bgp", {}).values())
    reach = snap.get("reach", {})
    path, bpath = snap.get("path", []), base.get("path", [])
    rpath, brpath = snap.get("rpath", []), base.get("rpath", [])
    loop = int(len(path) != len(set(path)))
    st = [ospf_def, bgp_def, sum(1 for v in reach.values() if not v), int(path != bpath), int(rpath != brpath),
          len(path) - len(bpath), loop, int(bool(path) and path[-1] != (bpath[-1] if bpath else None)),
          len(logs.splitlines())]
    return np.array(kw + st, dtype=float)


def suspect_devices(window: dict) -> list[str]:
    snap = window.get("snapshot", {})
    score: dict[str, float] = {}
    for r, (f, e) in snap.get("ospf", {}).items():
        score[r] = score.get(r, 0) + 2 * (e - f)
    for r, (u, e) in snap.get("bgp", {}).items():
        score[r] = score.get(r, 0) + 2 * (e - u)
    for r, lines in window.get("logs", {}).items():
        score[r] = score.get(r, 0) + min(len(lines), 20) / 10
    return [r for r, s in sorted(score.items(), key=lambda kv: -kv[1]) if s > 0][:3]


SYMPTOMS = {"ospf": "ospf_adjacency_problem", "bgp": "bgp_session_or_prefix_problem", "link": "link_state_change",
            "ip": "addressing_or_mtu_problem", "acl": "traffic_blocked_with_routes_present",
            "routing": "reachability_or_path_problem"}


class TriageService:
    def __init__(self):
        self.model = None
        if MODEL_PATH.exists():
            self.model = pickle.loads(MODEL_PATH.read_bytes())

    @staticmethod
    def train(records: list[dict], seed: int = 42) -> dict:
        from sklearn.ensemble import IsolationForest, RandomForestClassifier
        from sklearn.model_selection import cross_val_score

        X = np.array([features(r["window"]) for r in records])
        y = np.array([r["category"] for r in records])
        clf = RandomForestClassifier(n_estimators=300, random_state=seed, class_weight="balanced")
        cv = cross_val_score(clf, X, y, cv=min(5, max(2, min(np.unique(y, return_counts=True)[1]))),
                             scoring="f1_macro") if len(set(y)) > 1 else np.array([0.0])
        clf.fit(X, y)
        iso = IsolationForest(random_state=seed, contamination=0.05).fit(X)
        MODEL_PATH.parent.mkdir(exist_ok=True)
        MODEL_PATH.write_bytes(pickle.dumps({"clf": clf, "iso": iso, "version": f"triage-rf-{len(records)}"}))
        return {"n": len(records), "cv_f1_macro": float(cv.mean()), "classes": sorted(set(y))}

    def predict(self, window: dict, alert_id: str = "a-0") -> dict:
        x = features(window).reshape(1, -1)
        devs = suspect_devices(window)
        if self.model is None:
            ranked = [("routing", 0.5)]
            version = "untrained"
            anomaly = False
        else:
            clf = self.model["clf"]
            proba = clf.predict_proba(x)[0]
            ranked = sorted(zip(clf.classes_, proba), key=lambda kv: -kv[1])[:3]
            anomaly = bool(self.model["iso"].predict(x)[0] == -1)
            version = self.model["version"]
        out = {"schema_version": "1.0", "alert_id": alert_id, "model_version": version,
               "unknown_pattern": anomaly,
               "ranked_symptoms": [{"rank": i + 1, "symptom": SYMPTOMS.get(fam, fam), "family": fam,
                                    "devices": devs, "score": float(p)} for i, (fam, p) in enumerate(ranked) if p > 0.05]}
        return out
