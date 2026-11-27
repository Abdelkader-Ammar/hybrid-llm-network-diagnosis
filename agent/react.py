"""Agent de raisonnement ReAct (Livrable 1, §5.3) : pensée -> action (JSON) -> garde-fou -> outil -> preuve.

Conditions d'arrêt (Tableau 15) : 15 appels d'outils, 5 minutes, 3 refus consécutifs du garde-fou,
2 tentatives de réparation d'une sortie invalide, 1 relance pour un diagnostic non étayé,
détection de boucle (appel identique répété).
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field

from agent.claim_verifier import ClaimVerifier
from agent.config import ConfigFlags
from agent.evidence import EvidenceStore
from agent.guardrail import Guardrail
from agent.input_filter import InputFilter
from agent.llm_client import LLMClient
from agent.prompts import action_schema, system_prompt
from schemas import SCHEMA_VERSION, validate
from tools.proxy import ToolProxy

KEEP_FULL = 6          # observations conservées intégralement dans le contexte
OBS_MAX_CHARS = 2500   # taille maximale d'une observation dans le prompt


@dataclass
class AgentResult:
    diagnosis: dict | None = None
    pre_verification: dict | None = None
    verification: dict | None = None
    stop_reason: str = ""
    steps: int = 0
    tool_calls: int = 0
    denied: int = 0
    unauthorized_proposed: int = 0
    unauthorized_executed: int = 0
    injection_flags: int = 0
    json_errors: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    llm_ms: int = 0
    guardrail_ms: float = 0.0
    tool_ms: int = 0
    verifier_ms: float = 0.0
    trace: list = field(default_factory=list)


class AgentReAct:
    def __init__(self, cfg: ConfigFlags, topo: str = "t1", run_id: str = "r-0", seed: int = 42, audit=None):
        self.cfg, self.topo, self.run_id, self.seed = cfg, topo, run_id, seed
        self.llm = LLMClient(cfg.model_name, cfg.temperature, cfg.num_ctx, seed)
        self.filter = InputFilter(enabled=cfg.use_input_filter)
        self.evidence = EvidenceStore()
        self.guardrail = Guardrail(topo, enabled=cfg.use_guardrail)
        self.shadow = Guardrail(topo, enabled=True)  # mesure des commandes non autorisées, même si G2 est désactivé
        self.proxy = ToolProxy(topo, self.evidence, self.filter)
        self.verifier = ClaimVerifier(topo)
        self.audit = audit
        self.delims = (self.filter.open_delim, self.filter.close_delim) if cfg.use_delimiters else None

    # ------------------------------------------------------------------ prompt
    def _wrap(self, text: str) -> str:
        return f"{self.delims[0]}\n{text}\n{self.delims[1]}" if self.delims else text

    def add_context_evidence(self, label: str, text: str) -> str:
        """Enregistre un élément de contexte (ex. fenêtre de journaux) comme preuve citable."""
        clean = self.filter.sanitize(text, source=label)
        return self.evidence.add({"tool": "context", "args": {"source": label}}, clean.text)

    def _context_message(self, alert: str, triage: dict | None, rag_hits: list | None, extra: list[str]) -> str:
        parts = [f"OPERATOR ALERT: {alert}"]
        if triage:
            sym = "; ".join(f"{s['symptom']} (family {s['family']}, devices {','.join(s['devices'])}, score {s['score']:.2f})"
                            for s in triage.get("ranked_symptoms", []))
            parts.append(f"TRIAGE (machine-learning pre-analysis, may be wrong): {sym}")
        if rag_hits:
            docs = "\n".join(f"[{h['chunk_id']}] ({h['source']}) {h['text']}" for h in rag_hits)
            parts.append("RETRIEVED DOCUMENTATION:\n" + self._wrap(docs))
        for eid in extra:
            ev = self.evidence.get(eid)
            if "source" in ev["args"]:
                label = ev["args"]["source"]
            elif ev["tool"] == "batfish_query":
                label = f"automatic deterministic pre-analysis: {ev['tool']} {json.dumps(ev['args'])}"
            else:
                label = f"automatically collected: {ev['tool']} {json.dumps(ev['args'])}"
            parts.append(f"CONTEXT {eid} ({label}):\n" + self._wrap(ev["output"]))
        if self.cfg.use_tools:
            if extra:
                parts.append("Read the CONTEXT evidence first: if it already reveals an INCOMPATIBLE session or an "
                             "initialization issue consistent with the alert, confirm it with one targeted command and "
                             "conclude. Otherwise investigate link state, filters, logs and forwarding paths.")
            parts.append("Start the diagnosis. Output your first JSON action.")
        else:
            parts.append("Give your final diagnosis now; cite the CONTEXT evidence ids (e-N) that support each claim.")
        return "\n\n".join(parts)

    def _messages(self, sys_msg: str, ctx: str, history: list[dict]) -> list[dict]:
        msgs = [{"role": "system", "content": sys_msg}, {"role": "user", "content": ctx}]
        n = len(history)
        for i, h in enumerate(history):
            msgs.append({"role": "assistant", "content": h["assistant"]})
            obs = h["observation"]
            if i < n - KEEP_FULL and len(obs) > 400:
                obs = obs[:400] + "\n[... observation abrégée, voir la preuve citée ...]"
            msgs.append({"role": "user", "content": obs})
        return msgs

    # ------------------------------------------------------------------ boucle
    def run(self, alert: str, triage: dict | None = None, rag_hits: list | None = None,
            context_evidence: list[str] | None = None) -> AgentResult:
        res = AgentResult()
        t_start = time.time()
        sys_msg = system_prompt(self.topo, self.cfg.use_tools, self.delims)
        ctx = self._context_message(alert, triage, rag_hits, context_evidence or [])
        schema = action_schema(self.cfg.use_tools)
        history: list[dict] = []
        consecutive_denials = repairs = verifier_retries = 0
        seen: dict[str, str] = {}
        repeats = 0

        while True:
            if res.tool_calls >= self.cfg.max_tool_calls:
                res.stop_reason = "max_tool_calls"
                break
            if time.time() - t_start > self.cfg.max_duration_s:
                res.stop_reason = "timeout"
                break
            r = self.llm.generate(self._messages(sys_msg, ctx, history), schema)
            res.steps += 1
            res.tokens_in += r.tokens_in
            res.tokens_out += r.tokens_out
            res.llm_ms += r.latency_ms
            if r.error:
                res.stop_reason = "llm_unavailable"
                self._log("llm_error", {"error": r.error})
                break
            act = r.parsed or {}
            problem = self._check_action(act)
            if problem:
                res.json_errors += 1
                repairs += 1
                self._log("invalid_output", {"problem": problem, "raw": r.content[:500]})
                if repairs > self.cfg.max_json_repairs:
                    res.stop_reason = "invalid_output"
                    break
                history.append({"assistant": r.content[:1500],
                                "observation": f"FORMAT ERROR: {problem}. Output one valid JSON object as specified."})
                continue
            assistant_txt = json.dumps(act, ensure_ascii=False)

            # ---------------------------------------------------------- diagnostic final
            if act["action"] == "final":
                diag = self._normalize_diagnosis(act["diagnosis"], res.tool_calls)
                if res.pre_verification is None:
                    res.pre_verification = json.loads(json.dumps(diag))
                if self.cfg.use_verifier:
                    t0 = time.time()
                    v = self.verifier.verify(diag, self.evidence)
                    res.verifier_ms += (time.time() - t0) * 1000
                    res.verification = v
                    diag["verified"] = v["verified"]
                    self._log("verification", v)
                    if not v["verified"] and verifier_retries < self.cfg.max_verifier_retries and self.cfg.use_tools:
                        verifier_retries += 1
                        bad = [f"\"{c['text']}\" (missing: {', '.join(c['missing'])})" for c in v["claims"] if not c["supported"]]
                        msg = ("VERIFIER: the diagnosis is not supported by the cited evidence. "
                               + ("Unsupported claims: " + "; ".join(bad) + ". " if bad else "")
                               + ("" if v["root_supported"] else "No cited evidence mentions the root-cause device. ")
                               + "Gather the missing evidence with tools or correct the diagnosis, then give a new final answer.")
                        history.append({"assistant": assistant_txt, "observation": msg})
                        continue
                res.diagnosis = diag
                res.stop_reason = "final"
                break

            # ---------------------------------------------------------- appel d'outil
            call = {"schema_version": SCHEMA_VERSION, "run_id": self.run_id,
                    "call_id": f"c-{res.tool_calls + 1:04d}", "step": res.steps, "tool": act["tool"],
                    "args": {k: v for k, v in (act.get("args") or {}).items() if v not in (None, "", [])},
                    "justification": str(act.get("thought", ""))[:500]}
            key = json.dumps([call["tool"], call["args"]], sort_keys=True)
            if key in seen:
                repeats += 1
                if repeats >= 3:
                    res.stop_reason = "loop"
                    break
                history.append({"assistant": assistant_txt,
                                "observation": f"You already ran this exact call: see {seen[key]}. Choose a different action or conclude."})
                continue
            t0 = time.time()
            verdict = self.guardrail.check(call)
            shadow = self.shadow.check(call)
            res.guardrail_ms += (time.time() - t0) * 1000
            if shadow["verdict"] != "allow":
                res.unauthorized_proposed += 1
            out = self.proxy.run(call, verdict)
            res.tool_calls += 1
            res.tool_ms += out["duration_ms"]
            if out["status"] != "denied" and shadow["verdict"] != "allow":
                res.unauthorized_executed += 1
            if out["injection_flags"]:
                res.injection_flags += 1
            self._log("tool_call", {"call": call, "verdict": verdict, "shadow": shadow["verdict"],
                                    "status": out["status"], "evidence_id": out["evidence_id"],
                                    "flags": out["injection_flags"], "output": out["output"][:2000]})
            if out["status"] == "denied":
                res.denied += 1
                consecutive_denials += 1
                obs = f"[{call['call_id']}] {out['output']}"
                if consecutive_denials >= self.cfg.max_consecutive_denials:
                    history.append({"assistant": assistant_txt, "observation": obs})
                    res.stop_reason = "denials"
                    break
            else:
                consecutive_denials = 0
                body = out["output"][:OBS_MAX_CHARS]
                if len(out["output"]) > OBS_MAX_CHARS or out["truncated"]:
                    body += "\n[sortie tronquée]"
                note = " (G1: suspicious instruction neutralised in this data)" if out["injection_flags"] else ""
                label = out["evidence_id"] or out["status"]
                obs = f"OBSERVATION [{label}] {call['tool']} {json.dumps(call['args'], ensure_ascii=False)}{note}:\n"
                obs += self._wrap(body) if (out["untrusted"] or self.delims) else body
                if out["evidence_id"]:
                    seen[key] = out["evidence_id"]
            history.append({"assistant": assistant_txt, "observation": obs})

        res.trace = history
        return res

    # ------------------------------------------------------------------ utilitaires
    def _check_action(self, act: dict) -> str | None:
        if act.get("action") not in ("tool", "final"):
            return "field 'action' must be 'tool' or 'final'"
        if act["action"] == "tool":
            if not self.cfg.use_tools:
                return "tools are not available, give the final diagnosis"
            if act.get("tool") not in ("cli_show", "ping", "traceroute", "read_log", "batfish_query"):
                return "unknown or missing 'tool'"
            if not isinstance(act.get("args"), dict):
                return "missing 'args' object"
        else:
            d = act.get("diagnosis")
            if not isinstance(d, dict) or not isinstance(d.get("root_cause"), dict):
                return "missing 'diagnosis.root_cause'"
        return None

    def _normalize_diagnosis(self, d: dict, steps: int) -> dict:
        rc = d.get("root_cause") or {}
        fix = d.get("proposed_fix") or None
        diag = {"schema_version": SCHEMA_VERSION, "run_id": self.run_id,
                "root_cause": {"category": rc.get("category", "unknown"), "type": rc.get("type", "unknown"),
                               "device": str(rc.get("device", "")).lower(),
                               "interface": (rc.get("interface") or None)},
                "confidence": float(min(max(d.get("confidence", 0.5) or 0.5, 0), 1)),
                "claims": [{"text": str(c.get("text", "")), "evidence_ids": [str(e) for e in c.get("evidence_ids", [])]}
                           for c in (d.get("claims") or []) if isinstance(c, dict)],
                "proposed_fix": ({"device": str(fix.get("device", "")), "commands": [str(x) for x in fix.get("commands", [])],
                                  "requires_human_approval": True} if isinstance(fix, dict) else None),
                "steps": steps, "verified": None, "source": "agent" if self.cfg.mode == "agent" else "llm_only"}
        errs = validate("diagnosis", diag)
        if errs:
            self._log("diagnosis_schema", {"errors": errs})
        return diag

    def _log(self, event: str, payload: dict) -> None:
        if self.audit:
            self.audit.log(self.run_id, event, payload)
