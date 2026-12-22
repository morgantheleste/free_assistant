"""Correspondance entre les références SR_* des arbres et les réponses types de la base."""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

from free_assistant.flows.schema import Diagnosis, StandardResponseRef
from free_assistant.knowledge.loader import StandardReply

DEFAULT_SR_MAPPING = Path("data/flows/sr_mapping.json")

SrMapping = dict[str, tuple[str, ...]]


def load_sr_mapping(path: Path = DEFAULT_SR_MAPPING) -> SrMapping:
    """Lit la table {"SR_X": {"replies": [...], "comment": "..."}}.

    Une liste vide signifie : aucune réponse type équivalente dans la base.
    """
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {ref: tuple(entry["replies"]) for ref, entry in raw.items()}


def reply_key(reply: StandardReply) -> str:
    """Clé stable d'une réponse type : son code RTxxx, sinon son identifiant interne."""
    return reply.code or reply.id


def resolve_replies(
    ref: str, mapping: SrMapping, replies: Iterable[StandardReply]
) -> list[StandardReply]:
    """Réponses types associées à une référence SR_*, dans l'ordre de préférence."""
    by_key = {reply_key(r): r for r in replies}
    return [by_key[key] for key in mapping.get(ref, ()) if key in by_key]


def check_mapping(
    mapping: SrMapping, diagnoses: Sequence[Diagnosis], replies: Iterable[StandardReply]
) -> list[str]:
    """Liste les incohérences : référence sans entrée, entrée inutile, réponse inconnue."""
    known = {reply_key(r) for r in replies}
    used = {
        action.ref
        for diag in diagnoses
        for _node, _branch, action in diag.iter_actions()
        if isinstance(action, StandardResponseRef)
    }
    problems = [f"{ref} : absente de la table" for ref in sorted(used - mapping.keys())]
    problems += [f"{ref} : utilisée par aucun arbre" for ref in sorted(mapping.keys() - used)]
    for ref, keys in sorted(mapping.items()):
        problems += [f"{ref} : réponse type inconnue {key!r}" for key in keys if key not in known]
    return problems
