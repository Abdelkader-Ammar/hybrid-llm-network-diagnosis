"""Classe abstraite Tool : chaque outil concret est en lecture seule et n'est appelé que par le proxy."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod

SECRET_PATTERNS = [
    (re.compile(r"(neighbor \S+ password )\S+"), r"\1<masqué>"),
    (re.compile(r"(message-digest-key \d+ md5 )\S+"), r"\1<masqué>"),
    (re.compile(r"(authentication-key )\S+"), r"\1<masqué>"),
]


class ToolError(Exception):
    pass


def mask_secrets(text: str) -> str:
    for pat, repl in SECRET_PATTERNS:
        text = pat.sub(repl, text)
    return text


class Tool(ABC):
    name: str = ""
    untrusted_output: bool = False  # sortie pouvant contenir du texte contrôlé par un tiers

    def __init__(self, topo: str = "t1"):
        self.topo = topo

    @abstractmethod
    def execute(self, args: dict) -> str:
        """Exécute l'outil (arguments déjà validés par G2) et renvoie la sortie brute."""
