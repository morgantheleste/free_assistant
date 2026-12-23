"""Orientation d'une demande libre : arbre de diagnostic, action ou recherche."""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from free_assistant.actions import detect_action
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.retriever import KnowledgeBase, normalize
from free_assistant.llm.client import LLMClient

SEARCH = "recherche"

# Seules les actions courantes sont proposées au modèle ; les autres outils passent par /outil.
ACTIONS = {
    "schedule_appointment": "envoyer un technicien ou réserver un rendez-vous",
    "refresh_config": "renvoyer la configuration à la box ou au mobile",
    "ping_freebox": "tester à distance si la box est joignable",
    "open_ticket": "créer un ticket ou transmettre le dossier",
}

# Exemples par domaine d'arbre, puis par code. Aucun ne figure dans les jeux d'évaluation.
_TREE_EXAMPLES = {
    "ligne_fixe": ["le wifi rame depuis hier", "sa connexion saute dix fois par jour"],
    "mobile": ["pas de 4G dans son immeuble", "on l'entend mal quand il téléphone dehors"],
    "facturation_et_compte": ["sa banque a refusé le paiement, plus rien ne marche"],
}
_EXAMPLES = {
    SEARCH: ["la télécommande clignote en orange", "comment changer son RIB",
             "quel est le prix de l'option", "où voir ses consommations"],
    "schedule_appointment": ["envoie un technicien chez elle"],
    "refresh_config": ["renvoie les réglages à sa box"],
    "ping_freebox": ["vérifie que sa box est joignable"],
    "open_ticket": ["transmets le dossier au niveau 2"],
}

_QUESTION = re.compile(r"\s*(comment|pourquoi|ou|quand|combien|quel\w*|c'est quoi)\b")


@dataclass(frozen=True)
class Decision:
    intent: Literal["recherche", "diagnostic", "action"]
    target: str | None = None  # identifiant d'arbre ou nom d'outil


def _instructions(diagnoses: Sequence[Diagnosis]) -> str:
    lines = [
        "Tu orientes les demandes d'un conseiller du support Free. Réponds par un seul code.",
        "",
        "Pannes à diagnostiquer (l'abonné subit un problème : coupure, lenteur, rejet...) :",
    ]
    lines += [f"- {d.id} : {d.title}. {' ; '.join(d.entrypoint.signals)}" for d in diagnoses]
    lines += ["", "Actions (le conseiller veut que ce soit fait maintenant) :"]
    lines += [f"- {name} : {label}" for name, label in ACTIONS.items()]
    lines += [
        "",
        f"- {SEARCH} : question ou procédure (comment, où, quel...), ou problème qu'aucune des",
        "  pannes ci-dessus ne couvre (voyant, télécommande, chaîne TV, message d'erreur).",
        "",
        "Exemples :",
    ]
    for d in diagnoses:
        lines += [f'"{e}" -> {d.id}' for e in _TREE_EXAMPLES.get(d.domain, [])]
    for code, examples in _EXAMPLES.items():
        lines += [f'"{e}" -> {code}' for e in examples]
    return "\n".join(lines)


def route_by_rules(text: str, kb: KnowledgeBase) -> Decision:
    tool = detect_action(text)
    if tool:
        return Decision("action", tool)
    match = kb.select_diagnosis(text, 1)
    return Decision("diagnostic", match[0].item.id) if match else Decision(SEARCH)


def route_by_llm(text: str, kb: KnowledgeBase, llm: LLMClient) -> Decision:
    """Lève LLMError en cas de panne. Les ordres explicites n'attendent pas le modèle."""
    tool = detect_action(text)
    if tool:
        return Decision("action", tool)
    trees = [d.id for d in kb.diagnoses]
    code = llm.choose(_instructions(kb.diagnoses), text, [*trees, *ACTIONS, SEARCH])
    if code in trees:
        return Decision("diagnostic", code)
    if code in ACTIONS and not _QUESTION.match(normalize(text)):
        return Decision("action", code)
    return Decision(SEARCH)
