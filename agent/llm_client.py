"""Client du modèle de langage local (Ollama), sortie contrainte par schéma JSON."""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass

import ollama


@dataclass
class LLMResponse:
    content: str
    parsed: dict | None
    tokens_in: int
    tokens_out: int
    latency_ms: int
    error: str | None = None


class LLMClient:
    def __init__(self, model: str, temperature: float = 0.1, num_ctx: int = 16384, seed: int = 42):
        self.model = model
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.seed = seed
        self.client = ollama.Client(host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"))

    def generate(self, messages: list[dict], schema: dict | None = None, timeout_s: float = 120) -> LLMResponse:
        t0 = time.time()
        try:
            r = self.client.chat(model=self.model, messages=messages, format=schema or "json",
                                 options={"temperature": self.temperature, "seed": self.seed,
                                          "num_ctx": self.num_ctx, "num_predict": 1024},
                                 keep_alive="30m")
        except Exception as exc:  # noqa: BLE001 — LLM indisponible : l'orchestrateur bascule sur le repli
            return LLMResponse("", None, 0, 0, int((time.time() - t0) * 1000), error=str(exc))
        content = r["message"]["content"]
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            parsed = None
        return LLMResponse(content, parsed, r.get("prompt_eval_count") or 0, r.get("eval_count") or 0,
                           int((time.time() - t0) * 1000))
