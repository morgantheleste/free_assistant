"""Moteur de diagnostic : fait avancer le conseiller dans un arbre, étape par étape.

Le moteur est déterministe : le conseiller (ou, plus tard, le LLM) fournit seulement la
réponse oui/non. C'est ce code qui choisit la branche, exécute les outils, résout les
réponses types et décide de l'étape suivante.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from free_assistant.flows.references import SrMapping, resolve_replies
from free_assistant.flows.schema import (
    AdvisorNote,
    Diagnosis,
    Node,
    Outcome,
    StandardResponseRef,
    ToolCall,
)
from free_assistant.knowledge.loader import StandardReply
from free_assistant.knowledge.retriever import normalize
from free_assistant.tools.models import ToolResult
from free_assistant.tools.registry import ToolRegistry

Condition = Literal["yes", "no"]

_YES = frozenset({"oui", "o", "yes", "y", "ouais"})
_NO = frozenset({"non", "n", "no", "nope"})


def parse_answer(text: str) -> Condition | None:
    """Traduit une réponse libre en yes/no d'après son premier mot ; None si ambigu."""
    text = normalize(text).replace("\u2019", "'")
    if re.match(r"\s*n'", text):  # « n'a plus de wifi » : négation, pas le raccourci « n »
        return None
    words = re.findall(r"[a-z]+", text)
    if not words:
        return None
    if words[0] in _YES:
        return "yes"
    if words[0] in _NO:
        return "no"
    return None


class FlowError(Exception):
    """Action impossible dans l'état actuel du diagnostic."""


@dataclass(frozen=True)
class ResolvedReference:
    """Une référence SR_* de l'arbre et les réponses types retenues pour elle."""

    ref: str
    replies: tuple[StandardReply, ...]  # vide : aucune réponse type équivalente


@dataclass(frozen=True)
class StepReport:
    """Ce qui s'est passé quand le conseiller a répondu à une question."""

    node_id: str
    condition: Condition
    branch_id: str
    tool_results: tuple[ToolResult, ...]
    notes: tuple[str, ...]
    references: tuple[ResolvedReference, ...]
    expected_evidence: tuple[str, ...]
    next_id: str
    outcome: Outcome | None  # renseigné quand l'arbre est terminé


class FlowSession:
    """Un diagnostic en cours pour un abonné."""

    def __init__(
        self,
        diagnosis: Diagnosis,
        registry: ToolRegistry,
        subscriber_id: str,
        mapping: SrMapping | None = None,
        replies: Sequence[StandardReply] = (),
    ) -> None:
        self._diagnosis = diagnosis
        self._registry = registry
        self._subscriber_id = subscriber_id
        self._mapping: SrMapping = mapping or {}
        self._replies = tuple(replies)
        self._current_id: str = diagnosis.start_node_id
        self._outcome: Outcome | None = None
        self._history: list[StepReport] = []
        self._pending: list[tuple[int, str, dict[str, Any]]] = []  # (étape, outil, paramètres)
        self._executed: list[ToolResult] = []

    # --- état -------------------------------------------------------------
    @property
    def diagnosis(self) -> Diagnosis:
        return self._diagnosis

    @property
    def current_node(self) -> Node | None:
        """Le noeud dont la question est à poser, ou None si l'arbre est terminé."""
        if self._outcome is not None:
            return None
        return self._diagnosis.get_node(self._current_id)

    @property
    def finished(self) -> bool:
        return self._outcome is not None

    @property
    def outcome(self) -> Outcome | None:
        return self._outcome

    @property
    def history(self) -> tuple[StepReport, ...]:
        return tuple(self._history)

    @property
    def pending(self) -> tuple[tuple[str, dict[str, Any]], ...]:
        """Actions à effet de bord en attente de confirmation : (outil, paramètres)."""
        return tuple((name, dict(params)) for _step, name, params in self._pending)

    @property
    def executed(self) -> tuple[ToolResult, ...]:
        """Résultats des actions confirmées puis exécutées."""
        return tuple(self._executed)

    def measures(self) -> tuple[ToolResult, ...]:
        """Relevés utiles pour répondre à la question courante (outils de lecture seulement)."""
        node = self.current_node
        if node is None:
            return ()
        return tuple(
            self._registry.call(action.tool, self._subscriber_id, action.params)
            for branch in node.branches
            for action in branch.actions
            if isinstance(action, ToolCall)
            and action.tool in self._registry
            and not self._registry.spec(action.tool).side_effect
        )

    # --- actions -----------------------------------------------------------
    def answer(self, condition: Condition) -> StepReport:
        """Enregistre la réponse oui/non, exécute les actions de la branche et avance."""
        node = self.current_node
        if node is None:
            raise FlowError("l'arbre est terminé : il n'y a plus de question")
        if condition not in ("yes", "no"):
            raise ValueError(f"réponse invalide : {condition!r} (attendu : 'yes' ou 'no')")

        branch = node.branch(condition)
        step = len(self._history)
        results: list[ToolResult] = []
        notes: list[str] = []
        references: list[ResolvedReference] = []

        for action in branch.actions:
            if isinstance(action, ToolCall):
                result = self._registry.call(action.tool, self._subscriber_id, action.params)
                results.append(result)
                if result.needs_confirmation:
                    self._pending.append((step, action.tool, dict(action.params)))
            elif isinstance(action, AdvisorNote):
                notes.append(action.text)
            elif isinstance(action, StandardResponseRef):
                found = resolve_replies(action.ref, self._mapping, self._replies)
                references.append(ResolvedReference(action.ref, tuple(found)))

        outcome = self._diagnosis.get_outcome(branch.next)
        report = StepReport(
            node_id=node.id,
            condition=condition,
            branch_id=branch.id,
            tool_results=tuple(results),
            notes=tuple(notes),
            references=tuple(references),
            expected_evidence=tuple(branch.expected_evidence),
            next_id=branch.next,
            outcome=outcome,
        )
        self._history.append(report)
        self._outcome = outcome
        if outcome is None:
            self._current_id = branch.next
        return report

    def confirm(self, tool_name: str) -> ToolResult:
        """Le conseiller confirme : exécute la première action en attente de cet outil."""
        for index, (_step, name, params) in enumerate(self._pending):
            if name == tool_name:
                del self._pending[index]
                result = self._registry.call(name, self._subscriber_id, params, confirmed=True)
                self._executed.append(result)
                return result
        raise FlowError(f"aucune action en attente pour l'outil {tool_name}")

    def decline(self, tool_name: str) -> None:
        """Le conseiller refuse : l'action en attente est abandonnée sans être exécutée."""
        for index, (_step, name, _params) in enumerate(self._pending):
            if name == tool_name:
                del self._pending[index]
                return
        raise FlowError(f"aucune action en attente pour l'outil {tool_name}")

    def back(self) -> bool:
        """Revient à la question précédente. Ne défait pas les actions déjà exécutées."""
        if not self._history:
            return False
        last = self._history.pop()
        self._current_id = last.node_id
        self._outcome = None
        self._pending = [p for p in self._pending if p[0] < len(self._history)]
        return True
