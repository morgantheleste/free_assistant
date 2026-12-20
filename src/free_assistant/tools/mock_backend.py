"""Backend simulé : réponses cohérentes aux outils du support, avec pannes optionnelles."""

from __future__ import annotations

import random
from typing import Any

from free_assistant.tools.mock_data import APPOINTMENT_SLOTS, SUBSCRIBERS
from free_assistant.tools.models import ToolError

_PRIORITIES = {"low", "normal", "high"}
_APPOINTMENT_KINDS = {"intervention_technicien", "remplacement_materiel"}
_REFRESH_TARGETS = {"freebox": "ligne_fixe", "mobile_profile": "mobile"}


def _select(data: dict[str, Any], wanted: list[str] | None) -> dict[str, Any]:
    """Ne garde que les clés demandées ; signale celles qui n'existent pas."""
    if not wanted:
        return dict(data)
    found = {key: data[key] for key in wanted if key in data}
    missing = [key for key in wanted if key not in data]
    if missing:
        found["unavailable"] = missing
    return found


class MockBackend:
    """Simule les systèmes internes. Chaque méthode correspond à un outil."""

    def __init__(
        self,
        subscribers: dict[str, dict[str, Any]] | None = None,
        failure_rate: float = 0.0,
        seed: int = 42,
    ) -> None:
        self._subscribers = SUBSCRIBERS if subscribers is None else subscribers
        self._failure_rate = failure_rate
        self._rng = random.Random(seed)
        self._tickets: list[dict[str, Any]] = []
        self._appointments: list[dict[str, Any]] = []
        self._free_slots = list(APPOINTMENT_SLOTS)

    @property
    def tickets(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._tickets)

    # --- accès aux données ----------------------------------------------
    def _subscriber(self, subscriber_id: str, tool: str) -> dict[str, Any]:
        sub = self._subscribers.get(subscriber_id)
        if sub is None:
            raise ToolError(f"abonné inconnu : {subscriber_id}")
        if self._failure_rate and self._rng.random() < self._failure_rate:
            raise ToolError(f"{tool} : délai dépassé (panne simulée)")
        return sub

    def _data(self, subscriber_id: str, tool: str) -> dict[str, Any]:
        data = self._subscriber(subscriber_id, tool)["tools"].get(tool)
        if data is None:
            raise ToolError(f"{tool} : non applicable ou indisponible pour {subscriber_id}")
        return data

    # --- ligne fixe -------------------------------------------------------
    def line_metrics(self, subscriber_id: str, window_minutes: int = 60,
                     metrics: list[str] | None = None) -> dict[str, Any]:
        data = self._data(subscriber_id, "line_metrics")
        return {"window_minutes": window_minutes, "metrics": _select(data, metrics)}

    def speedtest_history(self, subscriber_id: str, days: int = 7) -> dict[str, Any]:
        if days < 1:
            raise ToolError("days doit être >= 1")
        tests = self._data(subscriber_id, "speedtest_history")["tests"]
        return {"days": days, "tests": tests[-days:]}

    def check_access_profile(self, subscriber_id: str,
                             fields: list[str] | None = None) -> dict[str, Any]:
        data = self._data(subscriber_id, "check_access_profile")
        return {"profile": _select(data, fields)}

    def ping_freebox(self, subscriber_id: str, count: int = 4) -> dict[str, Any]:
        return {"count": count, "result": self._data(subscriber_id, "ping_freebox")}

    # --- mobile -------------------------------------------------------------
    def network_incident_check(self, subscriber_id: str, radius_km: int = 5,
                               services: list[str] | None = None) -> dict[str, Any]:
        data = self._data(subscriber_id, "network_incident_check")
        return {"radius_km": radius_km, "services": _select(data, services)}

    def cell_capacity_snapshot(self, subscriber_id: str, window_minutes: int = 60,
                               kpis: list[str] | None = None) -> dict[str, Any]:
        data = self._data(subscriber_id, "cell_capacity_snapshot")
        return {"window_minutes": window_minutes, "kpis": _select(data, kpis)}

    def radio_quality_check(self, subscriber_id: str,
                            metrics: list[str] | None = None) -> dict[str, Any]:
        return {"metrics": _select(self._data(subscriber_id, "radio_quality_check"), metrics)}

    def check_subscriber_features(self, subscriber_id: str,
                                  features: list[str] | None = None) -> dict[str, Any]:
        data = self._data(subscriber_id, "check_subscriber_features")
        return {"features": _select(data, features)}

    def sim_health_check(self, subscriber_id: str,
                         checks: list[str] | None = None) -> dict[str, Any]:
        return {"checks": _select(self._data(subscriber_id, "sim_health_check"), checks)}

    # --- facturation et compte --------------------------------------------
    def payment_status(self, subscriber_id: str,
                       fields: list[str] | None = None) -> dict[str, Any]:
        return {"payment": _select(self._data(subscriber_id, "payment_status"), fields)}

    def portal_cache_check(self, subscriber_id: str,
                           checks: list[str] | None = None) -> dict[str, Any]:
        return {"checks": _select(self._data(subscriber_id, "portal_cache_check"), checks)}

    def reactivation_eta(self, subscriber_id: str,
                         after_payment_minutes_range: list[int] | None = None) -> dict[str, Any]:
        data = self._data(subscriber_id, "reactivation_eta")
        window = list(after_payment_minutes_range or data["default_range"])
        if len(window) != 2 or window[0] > window[1]:
            raise ToolError("after_payment_minutes_range doit être [min, max] avec min <= max")
        return {"estimated_minutes_range": window, "note": data["note"]}

    def account_validation(self, subscriber_id: str,
                           checks: list[str] | None = None) -> dict[str, Any]:
        return {"checks": _select(self._data(subscriber_id, "account_validation"), checks)}

    # --- actions à effet de bord (confirmation exigée par le registre) ----
    def open_ticket(self, subscriber_id: str, category: str,
                    priority: str = "normal") -> dict[str, Any]:
        self._subscriber(subscriber_id, "open_ticket")
        if priority not in _PRIORITIES:
            raise ToolError(f"priorité invalide : {priority} (attendu : {sorted(_PRIORITIES)})")
        ticket = {
            "ticket_id": f"TCK-{len(self._tickets) + 1:06d}",
            "subscriber_id": subscriber_id,
            "category": category,
            "priority": priority,
            "status": "open",
        }
        self._tickets.append(ticket)
        return dict(ticket)

    def refresh_config(self, subscriber_id: str, target: str = "freebox") -> dict[str, Any]:
        sub = self._subscriber(subscriber_id, "refresh_config")
        if target not in _REFRESH_TARGETS:
            raise ToolError(f"cible invalide : {target} (attendu : {sorted(_REFRESH_TARGETS)})")
        if sub["domain"] != _REFRESH_TARGETS[target]:
            raise ToolError(f"la cible {target} ne correspond pas à l'abonnement de {subscriber_id}")
        return {"target": target, "status": "queued", "eta_seconds": 120}

    def get_appointment_slots(self, subscriber_id: str,
                              kind: str = "intervention_technicien") -> dict[str, Any]:
        self._subscriber(subscriber_id, "get_appointment_slots")
        self._check_kind(kind)
        return {"kind": kind, "slots": list(self._free_slots)}

    def schedule_appointment(self, subscriber_id: str, kind: str, slot: str) -> dict[str, Any]:
        self._subscriber(subscriber_id, "schedule_appointment")
        self._check_kind(kind)
        if slot not in self._free_slots:
            raise ToolError(f"créneau indisponible : {slot}")
        self._free_slots.remove(slot)
        appointment = {
            "appointment_id": f"RDV-{len(self._appointments) + 1:05d}",
            "subscriber_id": subscriber_id,
            "kind": kind,
            "slot": slot,
        }
        self._appointments.append(appointment)
        return dict(appointment)

    @staticmethod
    def _check_kind(kind: str) -> None:
        if kind not in _APPOINTMENT_KINDS:
            raise ToolError(f"type de rendez-vous invalide : {kind}")
