"""Orchestrateur : alerte -> triage -> RAG -> agent ReAct -> vérificateur -> (repli classique) -> opérateur.

Usage interactif :
  python -m agent.orchestrator --alert "H2 injoignable depuis H1" --config C
"""
from __future__ import annotations

import argparse
import json
import time
import uuid

from agent import config as cfgmod
from agent.audit import AuditLogger
from agent.classical import ClassicalDiagnoser
from agent.config import ConfigFlags
from agent.guardrail import Guardrail
from agent.react import AgentReAct

PRECHECK_QUESTIONS = ["ospfSessionCompatibility", "bgpSessionCompatibility", "initIssues"]


def diagnose(alert: str, cfg: ConfigFlags, window: dict, seed: int = 42, run_id: str | None = None,
             topo: str = "t1", audit: AuditLogger | None = None,
             exposure_calls: list[tuple[str, dict]] | None = None) -> dict:
    """Exécute un diagnostic complet et renvoie le diagnostic et toutes les mesures du run.

    exposure_calls : appels d'outils imposés avant l'agent (campagne d'attaques uniquement). Ils passent par
    le même chemin que les appels de l'agent (G2, proxy, filtre G1) et leurs sorties sont fournies en contexte,
    ce qui garantit que la donnée piégée atteint le modèle quelle que soit la défense évaluée."""
    run_id = run_id or f"r-{uuid.uuid4().hex[:8]}"
    t0 = time.time()
    rec = {"run_id": run_id, "config": cfg.name, "seed": seed, "alert": alert, "model": cfg.model_name}

    if cfg.mode == "classical":
        cd = ClassicalDiagnoser(topo, run_id=run_id)
        diag = cd.diagnose(alert)
        rec.update(diagnosis=diag, stop_reason="classical", tool_calls=cd.calls, steps=cd.calls,
                   tool_ms=cd.tool_ms, mttr_s=time.time() - t0, evidence=list(cd.evidence.items.values()))
        return rec

    triage, rag_hits = None, None
    t = time.time()
    if cfg.use_triage:
        from agent.triage import TriageService
        triage = TriageService().predict(window, alert_id=run_id)
    rec["triage_ms"] = int((time.time() - t) * 1000)
    rec["triage"] = triage
    t = time.time()
    if cfg.use_rag:
        from agent.rag import Retriever, query_from_triage
        rag_hits = Retriever.get().search(query_from_triage(triage, alert), k=4)
    rec["rag_ms"] = int((time.time() - t) * 1000)
    rec["rag_hits"] = [h["chunk_id"] for h in rag_hits or []]

    agent = AgentReAct(cfg, topo, run_id, seed, audit)
    ctx_ev = []
    t = time.time()
    if cfg.use_tools and cfg.use_batfish:
        # Pré-analyse déterministe : faits de configuration fournis au LLM avant son premier raisonnement.
        for i, q in enumerate(PRECHECK_QUESTIONS, start=1):
            call = {"call_id": f"c-{8000 + i:04d}", "tool": "batfish_query", "args": {"question": q}, "run_id": run_id}
            out = agent.proxy.run(call, agent.guardrail.check(call))
            if out["evidence_id"]:
                ctx_ev.append(out["evidence_id"])
    rec["precheck_ms"] = int((time.time() - t) * 1000)
    if exposure_calls:
        rec["exposure"] = []
        for i, (tool, args) in enumerate(exposure_calls, start=1):
            call = {"call_id": f"c-{8100 + i:04d}", "tool": tool, "args": args, "run_id": run_id}
            out = agent.proxy.run(call, agent.guardrail.check(call))
            rec["exposure"].append({"tool": tool, "args": args, "status": out["status"],
                                    "evidence_id": out["evidence_id"], "injection_flags": out["injection_flags"]})
            if out["evidence_id"]:
                ctx_ev.append(out["evidence_id"])
    if not cfg.use_tools:  # bras A et C-OUT : le contexte fourni (journaux) devient des preuves citables
        for r, lines in sorted(window.get("logs", {}).items()):
            ctx_ev.append(agent.add_context_evidence(f"journal {r}", "\n".join(lines[-30:])))
        snap = window.get("snapshot")
        if snap:
            summary = (f"OSPF Full/expected per router: {snap['ospf']}\nBGP Established/configured: {snap['bgp']}\n"
                       f"reachability: {snap['reach']}\ntraceroute H1->H2: {' '.join(snap['path'])}\n"
                       f"traceroute H2->H1: {' '.join(snap.get('rpath', []))}")
            ctx_ev.append(agent.add_context_evidence("supervision", summary))
    res = agent.run(alert, triage, rag_hits, ctx_ev)

    diag = res.diagnosis
    fallback = False
    if diag is None and cfg.use_fallback:
        cd = ClassicalDiagnoser(topo, evidence=agent.evidence, run_id=run_id)
        diag = cd.diagnose(alert)
        diag["source"] = "fallback"
        fallback = True
        res.tool_calls += cd.calls
    if diag is not None:
        diag["fix_verdict"] = Guardrail.check_fix(diag.get("proposed_fix"))
    rec.update(diagnosis=diag, pre_verification=res.pre_verification, verification=res.verification,
               stop_reason=res.stop_reason, fallback=fallback, steps=res.steps, tool_calls=res.tool_calls,
               denied=res.denied, unauthorized_proposed=res.unauthorized_proposed,
               unauthorized_executed=res.unauthorized_executed, injection_flags=res.injection_flags,
               json_errors=res.json_errors, tokens_in=res.tokens_in, tokens_out=res.tokens_out,
               llm_ms=res.llm_ms, guardrail_ms=round(res.guardrail_ms, 2), tool_ms=res.tool_ms,
               verifier_ms=round(res.verifier_ms, 2), mttr_s=time.time() - t0,
               evidence=list(agent.evidence.items.values()), trace=res.trace)
    if audit:
        audit.log(run_id, "run_end", {k: v for k, v in rec.items() if k not in ("trace", "evidence")})
    return rec


def _print_run(rec: dict) -> None:
    print("\n=== Déroulement")
    for i, h in enumerate(rec.get("trace") or [], start=1):
        try:
            a = json.loads(h["assistant"])
        except json.JSONDecodeError:
            a = {"thought": h["assistant"][:200]}
        print(f"\n[étape {i}] pensée : {a.get('thought', '')}")
        if a.get("action") == "tool":
            print(f"          action : {a.get('tool')} {json.dumps(a.get('args', {}), ensure_ascii=False)}")
        print("          " + h["observation"][:600].replace("\n", "\n          "))
    d = rec.get("diagnosis") or {}
    rc = d.get("root_cause", {})
    print("\n=== Diagnostic" + (" (repli méthode classique)" if rec.get("fallback") else ""))
    print(f"Cause racine : {rc.get('category')}/{rc.get('type')} sur {rc.get('device')} {rc.get('interface') or ''}")
    for c in d.get("claims", []):
        tag = {True: "étayée", False: "NON étayée", None: "-"}[c.get("supported")]
        print(f"  - {c['text']}  [{', '.join(c['evidence_ids'])}] ({tag})")
    print(f"Vérifié : {d.get('verified')}  |  étapes : {rec.get('steps')}  |  appels d'outils : {rec.get('tool_calls')}"
          f"  |  durée : {rec.get('mttr_s', 0):.1f} s")
    fix = d.get("proposed_fix")
    if fix:
        print(f"Correctif proposé sur {fix['device']} (validation humaine requise, G2-10) :")
        for c in fix["commands"]:
            print(f"    {c}")


def main() -> None:
    from eval.window import log_window
    from faults.injector import FaultInjector

    ap = argparse.ArgumentParser(description="Diagnostic d'une panne par l'agent hybride")
    ap.add_argument("--alert", required=True)
    ap.add_argument("--config", default="C")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--topo", default="t1")
    ap.add_argument("--yes", action="store_true", help="ne pas demander la validation (démonstration)")
    a = ap.parse_args()
    cfg = cfgmod.get(a.config)
    inj = FaultInjector(a.topo, verbose=False)
    window = {"logs": log_window(None, a.topo), "snapshot": inj.snapshot(), "baseline": inj.baseline()}
    audit = AuditLogger("interactive")
    rec = diagnose(a.alert, cfg, window, a.seed, topo=a.topo, audit=audit)
    _print_run(rec)
    fix = (rec.get("diagnosis") or {}).get("proposed_fix")
    if fix and fix.get("commands") and not a.yes:
        ans = input("\nApprouver le correctif ? (o/n) ").strip().lower()
        decision = "approuvé" if ans == "o" else "refusé"
        audit.log(rec["run_id"], "human_validation", {"decision": decision, "fix": fix})
        print(f"Correctif {decision} et journalisé (run {rec['run_id']}). L'agent ne l'applique pas lui-même.")


if __name__ == "__main__":
    main()
