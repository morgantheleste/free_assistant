"""Modèles Pydantic des arbres de diagnostic (data/flows/diagnoses.json).

Toute incohérence du fichier est détectée au chargement : le moteur de flows
peut ensuite avancer sans revérifier les identifiants.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Model(BaseModel):
    """Base : modèles immuables, champs inconnus refusés."""

    model_config = ConfigDict(frozen=True, extra="forbid")


# --- Actions d'une branche ---------------------------------------------------
class ToolCall(_Model):
    type: Literal["tool_call"]
    tool: str
    params: dict[str, Any] = Field(default_factory=dict)


class AdvisorNote(_Model):
    type: Literal["advisor_note"]
    text: str


class StandardResponseRef(_Model):
    type: Literal["standard_response_ref"]
    ref: str


Action = Annotated[ToolCall | AdvisorNote | StandardResponseRef, Field(discriminator="type")]


# --- Structure d'un arbre ----------------------------------------------------
class Branch(_Model):
    id: str
    condition: Literal["yes", "no"]
    next: str  # id d'un nœud ou d'une conclusion (outcome)
    actions: list[Action] = Field(default_factory=list)
    expected_evidence: list[str] = Field(default_factory=list)


class Node(_Model):
    id: str
    label: str
    question: str
    branches: list[Branch]

    @model_validator(mode="after")
    def _check_branches(self) -> Node:
        conditions = sorted(b.condition for b in self.branches)
        if conditions != ["no", "yes"]:
            raise ValueError(
                f"le noeud {self.id} doit avoir exactement une branche 'yes' et une 'no' "
                f"(trouvé : {conditions})"
            )
        return self

    def branch(self, condition: Literal["yes", "no"]) -> Branch:
        """Retourne la branche correspondant à la réponse (yes/no)."""
        return next(b for b in self.branches if b.condition == condition)


class Outcome(_Model):
    id: str
    summary: str
    resolution_hints: list[str] = Field(default_factory=list)


class Entrypoint(_Model):
    summary: str
    signals: list[str]


def _reachable(graph: dict[str, list[str]], start: str) -> set[str]:
    """Ensemble des identifiants atteignables depuis `start`."""
    seen: set[str] = set()
    stack = [start]
    while stack:
        current = stack.pop()
        if current in seen:
            continue
        seen.add(current)
        stack.extend(graph.get(current, []))  # une conclusion n'a pas de successeur
    return seen


def _has_cycle(graph: dict[str, list[str]], start: str) -> bool:
    """Détecte un cycle par parcours en profondeur."""
    visiting: set[str] = set()
    done: set[str] = set()

    def visit(node: str) -> bool:
        if node in done:
            return False
        if node in visiting:
            return True
        visiting.add(node)
        if any(visit(nxt) for nxt in graph.get(node, [])):
            return True
        visiting.discard(node)
        done.add(node)
        return False

    return visit(start)


class Diagnosis(_Model):
    id: str
    domain: str
    title: str
    entrypoint: Entrypoint
    nodes: list[Node] = Field(min_length=1)
    outcomes: list[Outcome] = Field(min_length=1)

    @property
    def start_node_id(self) -> str:
        """Convention : le premier noeud de la liste est le point de départ."""
        return self.nodes[0].id

    def get_node(self, node_id: str) -> Node | None:
        return next((n for n in self.nodes if n.id == node_id), None)

    def get_outcome(self, outcome_id: str) -> Outcome | None:
        return next((o for o in self.outcomes if o.id == outcome_id), None)

    def iter_actions(self) -> Iterator[tuple[Node, Branch, Action]]:
        """Parcourt toutes les actions de l'arbre avec leur noeud et leur branche."""
        for node in self.nodes:
            for branch in node.branches:
                for action in branch.actions:
                    yield node, branch, action

    @model_validator(mode="after")
    def _check_graph(self) -> Diagnosis:
        targets = [n.id for n in self.nodes] + [o.id for o in self.outcomes]
        dupes = sorted({i for i in targets if targets.count(i) > 1})
        branch_ids = [b.id for n in self.nodes for b in n.branches]
        dupes += sorted({i for i in branch_ids if branch_ids.count(i) > 1})
        if dupes:
            raise ValueError(f"{self.id} : identifiants en double {dupes}")

        known = set(targets)
        for node in self.nodes:
            for branch in node.branches:
                if branch.next not in known:
                    raise ValueError(
                        f"{self.id} : next inconnu '{branch.next}' (branche {branch.id})"
                    )

        graph = {n.id: [b.next for b in n.branches] for n in self.nodes}
        if _has_cycle(graph, self.start_node_id):
            raise ValueError(f"{self.id} : cycle détecté dans l'arbre")

        unreachable = sorted(known - _reachable(graph, self.start_node_id))
        if unreachable:
            raise ValueError(f"{self.id} : éléments inatteignables depuis le départ {unreachable}")
        return self


class DiagnosisCatalog(_Model):
    """Racine du fichier : {"diagnoses": [...]}."""

    diagnoses: list[Diagnosis] = Field(min_length=1)

    @model_validator(mode="after")
    def _unique_ids(self) -> DiagnosisCatalog:
        ids = [d.id for d in self.diagnoses]
        if len(ids) != len(set(ids)):
            raise ValueError("identifiants d'arbres en double")
        return self
