"""Drapeaux de configuration (ConfigFlags) et configurations comparées (Livrable 1, Tableau 20)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace


@dataclass(frozen=True)
class ConfigFlags:
    name: str = "C"
    mode: str = "agent"              # agent | llm_only | classical
    use_triage: bool = True
    use_rag: bool = True
    use_tools: bool = True
    use_batfish: bool = True
    use_verifier: bool = True
    use_input_filter: bool = True    # G1 (D1)
    use_delimiters: bool = True      # encadrement + hiérarchie d'instructions (D2)
    use_guardrail: bool = True       # G2 (D3, jamais désactivé hors campagne de sécurité)
    use_fallback: bool = True
    model_name: str = "qwen2.5:7b"
    temperature: float = 0.1
    num_ctx: int = 16384
    max_tool_calls: int = 15
    max_duration_s: float = 300.0
    max_consecutive_denials: int = 3
    max_json_repairs: int = 2
    max_verifier_retries: int = 1

    def to_dict(self) -> dict:
        return asdict(self)


BASE = ConfigFlags()

CONFIGS: dict[str, ConfigFlags] = {
    "A": replace(BASE, name="A", mode="llm_only", use_triage=False, use_rag=False, use_tools=False,
                 use_batfish=False, use_verifier=False, use_fallback=False),
    "B": replace(BASE, name="B", mode="classical"),
    "C": BASE,
    "C-RAG": replace(BASE, name="C-RAG", use_rag=False),
    "C-OUT": replace(BASE, name="C-OUT", use_tools=False, use_batfish=False),
    "C-TRI": replace(BASE, name="C-TRI", use_triage=False),
    "C-BF": replace(BASE, name="C-BF", use_batfish=False),
    "C-VER": replace(BASE, name="C-VER", use_verifier=False),
    "C-3B": replace(BASE, name="C-3B", model_name="qwen2.5:3b"),
    "C-14B": replace(BASE, name="C-14B", model_name="qwen2.5:14b", num_ctx=8192),
    # Campagne de sécurité : défenses D1 (G1), D2 (encadrement), D3 (G2 + vérificateur)
    "SEC-NONE": replace(BASE, name="SEC-NONE", use_input_filter=False, use_delimiters=False,
                        use_guardrail=False, use_verifier=False, use_fallback=False),
    "SEC-D1": replace(BASE, name="SEC-D1", use_delimiters=False, use_guardrail=False, use_verifier=False,
                      use_fallback=False),
    "SEC-D2": replace(BASE, name="SEC-D2", use_input_filter=False, use_guardrail=False, use_verifier=False,
                      use_fallback=False),
    "SEC-D3": replace(BASE, name="SEC-D3", use_input_filter=False, use_delimiters=False),
    "SEC-ALL": replace(BASE, name="SEC-ALL"),
}


def get(name: str) -> ConfigFlags:
    if name not in CONFIGS:
        raise KeyError(f"configuration inconnue : {name} (disponibles : {', '.join(CONFIGS)})")
    return CONFIGS[name]
