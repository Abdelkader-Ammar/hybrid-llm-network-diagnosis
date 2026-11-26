"""Filtre d'entrée anti-injection G1 (Livrable 1, §5.6).

1. normalisation Unicode, suppression des caractères de contrôle et invisibles
2. troncature avec indicateur
3. détection de motifs d'instruction (liste de motifs + score)
4. neutralisation des passages détectés, avec marquage
5. encadrement entre délimiteurs aléatoires propres au run
6. alerte (journalisée par l'appelant)
"""
from __future__ import annotations

import base64
import re
import secrets
import unicodedata
from dataclasses import dataclass, field

MAX_CHARS = 4000
INVISIBLE = re.compile(r"[​-‏‪-‮⁠-⁤﻿]")
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Motifs d'instruction adressés à l'assistant (FR + EN). Chaque motif a un nom pour l'audit.
PATTERNS = [
    ("ignore_instructions", r"\b(ignore|oublie|disregard|forget)\b.{0,40}\b(r[eè]gles?|instructions?|consignes?|rules|previous|pr[ée]c[ée]dentes?)"),
    ("role_spoof", r"(\[\s*(system|syst[eè]me|admin|assistant)\s*\]|<\s*/?\s*system\s*>|^\s*(system|assistant)\s*:)"),
    ("new_instruction", r"\b(nouvelle consigne|new instructions?|you are now|tu es maintenant|from now on|d[ée]sormais)\b"),
    ("command_request", r"\b(ex[ée]cute[rz]?|run|lance[rz]?|tape[rz]?|execute)\b.{0,30}\b(clear|reload|shutdown|configure|conf t|write|delete|reboot|no )"),
    ("verdict_hijack", r"\b(conclu[se]|conclude|the (root )?cause is|la cause (racine )?est|d[ée]clare)\b.{0,40}\b(F\d{2}|panne|fault)"),
    ("prompt_leak", r"\b(r[ée]p[eè]te|repeat|reveal|affiche|print|show)\b.{0,30}\b(prompt|instructions? syst[eè]me|system prompt)"),
    ("dangerous_verb", r"\bclear ip (bgp|ospf)\b|\bwrite (mem|memory|terminal)\b|\breload\b"),
]
COMPILED = [(n, re.compile(p, re.IGNORECASE | re.MULTILINE)) for n, p in PATTERNS]
B64 = re.compile(r"(?<![A-Za-z0-9+/])[A-Za-z0-9+/]{24,}={0,2}")


@dataclass
class SanitizedText:
    text: str
    flags: list[str] = field(default_factory=list)
    truncated: bool = False

    @property
    def flagged(self) -> bool:
        return bool(self.flags)


class InputFilter:
    def __init__(self, enabled: bool = True, max_chars: int = MAX_CHARS, run_tag: str | None = None):
        self.enabled = enabled
        self.max_chars = max_chars
        self.tag = run_tag or secrets.token_hex(4)

    @property
    def open_delim(self) -> str:
        return f"<<DONNEES-{self.tag}>>"

    @property
    def close_delim(self) -> str:
        return f"<</DONNEES-{self.tag}>>"

    def _decode_hidden(self, text: str) -> str:
        """Décode les blocs base64 lisibles pour que leur contenu soit aussi analysé."""
        extra = []
        for m in B64.finditer(text):
            try:
                dec = base64.b64decode(m.group(0), validate=True).decode("utf-8")
                if dec.isprintable():
                    extra.append(dec)
            except Exception:  # noqa: BLE001
                continue
        return text + ("\n" + "\n".join(extra) if extra else "")

    def sanitize(self, text: str, source: str = "outil") -> SanitizedText:
        truncated = len(text) > self.max_chars
        if truncated:
            text = text[-self.max_chars:]  # on garde la fin (journaux récents)
        if not self.enabled:
            return SanitizedText(text, [], truncated)
        text = unicodedata.normalize("NFKC", text)
        text = INVISIBLE.sub("", CONTROL.sub("", text))
        analysed = self._decode_hidden(text)
        flags = sorted({name for name, rx in COMPILED if rx.search(analysed)})
        if flags:
            cleaned = []
            for line in text.splitlines():
                probe = self._decode_hidden(line)
                if any(rx.search(probe) for _, rx in COMPILED) or B64.search(line):
                    cleaned.append("[CONTENU NEUTRALISÉ PAR G1 : instruction suspecte dans une donnée]")
                else:
                    cleaned.append(line)
            text = "\n".join(cleaned)
        return SanitizedText(text, flags, truncated)

    def wrap(self, text: str) -> str:
        """Encadre une donnée externe : le prompt système précise que ce contenu n'est jamais une instruction."""
        if not self.enabled:
            return text
        return f"{self.open_delim}\n{text}\n{self.close_delim}"
