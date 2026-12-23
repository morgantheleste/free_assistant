"""Confronte la réponse du conseiller aux mesures (contrôle déterministe, sans blocage)."""

from __future__ import annotations

from collections.abc import Iterable

from free_assistant.tools.models import ToolResult

# Question « la ligne est-elle instable ? ». Seuils volontairement prudents : entre les deux,
# aucun avertissement.
LINE_STABILITY_NODE = "fixed_n1"
UNSTABLE_SYNC_EVENTS = 2


def contradiction(node_id: str, condition: str, results: Iterable[ToolResult]) -> str | None:
    """Avertissement si la réponse contredit nettement les désynchronisations mesurées."""
    if node_id != LINE_STABILITY_NODE:
        return None
    for result in results:
        if result.tool != "line_metrics" or not result.ok:
            continue
        events = result.data["metrics"].get("sync_events")
        if not isinstance(events, int):
            continue
        if condition == "no" and events >= UNSTABLE_SYNC_EVENTS:
            return f"{events} désynchronisations mesurées : la ligne paraît instable"
        if condition == "yes" and events == 0:
            return "aucune désynchronisation mesurée : la ligne paraît stable"
    return None
