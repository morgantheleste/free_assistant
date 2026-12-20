"""Types communs aux outils simulés."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


class ToolError(Exception):
    """Erreur d'un outil (le message est destiné au conseiller)."""


@dataclass(frozen=True)
class ToolResult:
    """Résultat d'un appel d'outil : succès avec données, ou échec avec message."""

    tool: str
    ok: bool
    data: dict[str, Any] | None = None
    error: str | None = None
    needs_confirmation: bool = False
