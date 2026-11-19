"""Schémas JSON versionnés des messages entre modules (Livrable 1, §5.4). Version 1.0, figée."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import jsonschema

SCHEMA_DIR = Path(__file__).resolve().parent
SCHEMA_VERSION = "1.0"


@lru_cache(maxsize=None)
def load(name: str) -> dict:
    return json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text())


def validate(name: str, obj: dict) -> list[str]:
    """Retourne la liste des erreurs de validation (vide si conforme)."""
    validator = jsonschema.Draft202012Validator(load(name))
    return [f"{'/'.join(map(str, e.path)) or '<racine>'}: {e.message}" for e in validator.iter_errors(obj)]
