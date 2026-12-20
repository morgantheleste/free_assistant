"""Chargement et validation du fichier des arbres de diagnostic."""

from __future__ import annotations

import json
from pathlib import Path

from free_assistant.flows.schema import Diagnosis, DiagnosisCatalog

DEFAULT_DIAGNOSES = Path("data/flows/diagnoses.json")


def load_diagnoses(path: Path = DEFAULT_DIAGNOSES) -> list[Diagnosis]:
    """Lit le JSON, le valide (structure et cohérence du graphe) et renvoie les arbres."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    return DiagnosisCatalog.model_validate(raw).diagnoses
