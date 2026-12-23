"""Demandes d'action en langage naturel : détection par règles, créneaux, affichage."""

from __future__ import annotations

import inspect
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Any

from free_assistant.knowledge.retriever import normalize
from free_assistant.tools.models import ToolResult

_DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")

# Un verbe d'action est exigé : « comment déplacer un rendez-vous ? » reste une recherche.
_RULES: list[tuple[str, re.Pattern[str]]] = [
    (
        "schedule_appointment",
        re.compile(
            r"\b(prend\w*|planifi\w*|reserv\w*|fixe\w*|program\w*|cale\w*)\b.*"
            r"\b(rdv|rendez[ -]vous|technicien|intervention)\b"
        ),
    ),
    (
        "refresh_config",
        re.compile(
            r"\b(rafraichi\w*|refresh|recharge\w*|relance\w*|renvoie\w*)\b.*"
            r"\b(config\w*|profil|freebox|box)\b"
        ),
    ),
    ("ping_freebox", re.compile(r"\bping\w*\b")),
    ("open_ticket", re.compile(r"\b(ouvr\w*|cree\w*)\b.*\bticket\b")),
]


def detect_action(text: str) -> str | None:
    """Outil demandé explicitement, ou None."""
    text = normalize(text)
    if re.match(r"\s*(comment|pourquoi|est[ -]ce|peut[ -]on)\b", text):
        return None
    return next((tool for tool, pattern in _RULES if pattern.search(text)), None)


def slot_label(slot: str) -> str:
    """'2026-12-22 08:00-12:00' -> 'mardi 22/12, 08:00-12:00'."""
    date, _, hours = slot.partition(" ")
    day = datetime.strptime(date, "%Y-%m-%d")
    return f"{_DAYS[day.weekday()]} {day:%d/%m}, {hours}"


def match_slots(text: str, slots: Sequence[str]) -> list[str]:
    """Créneaux compatibles avec le jour et le moment cités ; tous si rien n'est cité."""
    text = normalize(text)
    days = [d for d in _DAYS if d in text]
    afternoon = re.search(r"apres[ -]?midi", text) is not None
    morning = "matin" in text
    found = []
    for slot in slots:
        label = slot_label(slot)
        is_morning = int(slot.partition(" ")[2][:2]) < 12
        if days and label.split()[0] not in days:
            continue
        if morning != afternoon and is_morning != morning:
            continue
        found.append(slot)
    return found


def parse_params(func: Callable[..., Any], words: Sequence[str]) -> dict[str, Any]:
    """Convertit ['days=3', 'metrics=a,b'] selon la signature de l'outil (ValueError sinon)."""
    signature = inspect.signature(func).parameters
    params: dict[str, Any] = {}
    for word in words:
        key, sep, value = word.partition("=")
        if not sep:
            raise ValueError(f"paramètre mal formé : {word} (attendu : nom=valeur)")
        kind = str(signature[key].annotation) if key in signature else "str"
        if "list" in kind:
            params[key] = [int(v) if "int" in kind else v for v in value.split(",")]
        else:
            params[key] = int(value) if "int" in kind else value
    return params


def format_data(value: Any) -> str:
    """Met en forme le résultat d'un outil sur une ligne lisible."""
    if isinstance(value, dict):
        return ", ".join(f"{k}={format_data(v)}" for k, v in value.items())
    if isinstance(value, list):
        if value and all(isinstance(v, dict) for v in value):
            return f"{len(value)} entrées"
        return "[" + ", ".join(format_data(v) for v in value) + "]"
    return str(value)


def format_result(result: ToolResult) -> str:
    if not result.ok:
        return f"ERREUR : {result.error}"
    if result.tool == "speedtest_history" and result.data["tests"]:
        downs = [t["down_mbps"] for t in result.data["tests"]]
        return (
            f"débit descendant de {min(downs)} à {max(downs)} Mbit/s "
            f"sur {len(downs)} tests (dernier : {downs[-1]})"
        )
    return format_data(result.data)
