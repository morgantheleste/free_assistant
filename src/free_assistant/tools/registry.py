"""Registre des outils : catalogue, validation des paramètres, exécution sûre."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from free_assistant.tools.mock_backend import MockBackend
from free_assistant.tools.models import ToolError, ToolResult


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    side_effect: bool  # True : modifie un état, confirmation du conseiller exigée
    func: Callable[..., dict[str, Any]]


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolSpec] = {}

    def register(self, name: str, func: Callable[..., dict[str, Any]],
                 description: str, side_effect: bool = False) -> None:
        self._tools[name] = ToolSpec(name, description, side_effect, func)

    def __contains__(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return sorted(self._tools)

    def spec(self, name: str) -> ToolSpec:
        return self._tools[name]

    def specs(self) -> list[dict[str, Any]]:
        """Description des outils (affichage, et plus tard tool calling du LLM)."""
        return [
            {"name": s.name, "description": s.description, "side_effect": s.side_effect}
            for s in self._tools.values()
        ]

    def validate(self, name: str, params: dict[str, Any]) -> str | None:
        """Retourne un message d'erreur si l'outil ou ses paramètres sont invalides."""
        spec = self._tools.get(name)
        if spec is None:
            return f"outil inconnu : {name}"
        try:
            inspect.signature(spec.func).bind("<abonné>", **params)
        except TypeError as exc:
            return f"paramètres invalides pour {name} : {exc}"
        return None

    def call(self, name: str, subscriber_id: str, params: dict[str, Any] | None = None,
             *, confirmed: bool = False) -> ToolResult:
        """Exécute un outil. Ne lève jamais : les erreurs sont dans le ToolResult."""
        params = params or {}
        error = self.validate(name, params)
        if error:
            return ToolResult(name, ok=False, error=error)
        spec = self._tools[name]
        if spec.side_effect and not confirmed:
            return ToolResult(name, ok=False, needs_confirmation=True,
                              error="confirmation du conseiller requise avant exécution")
        try:
            data = spec.func(subscriber_id, **params)
        except ToolError as exc:
            return ToolResult(name, ok=False, error=str(exc))
        return ToolResult(name, ok=True, data=data)


# (nom, description, effet de bord)
_CATALOG: list[tuple[str, str, bool]] = [
    ("line_metrics", "Métriques de la ligne fixe (synchro, SNR, CRC, FEC, atténuation).", False),
    ("speedtest_history", "Historique des tests de débit de la ligne fixe.", False),
    ("check_access_profile", "Profil d'accès et débit provisionné de la ligne fixe.", False),
    ("ping_freebox", "Ping de la Freebox (perte de paquets, latence).", False),
    ("network_incident_check", "Incidents réseau mobile à proximité de l'abonné.", False),
    ("cell_capacity_snapshot", "Charge et qualité de la cellule radio de l'abonné.", False),
    ("radio_quality_check", "Qualité radio du terminal (RSRP, RSRQ, SINR, handover).", False),
    ("check_subscriber_features", "Options activées (VoLTE, VoWiFi, 5G).", False),
    ("sim_health_check", "État de la SIM (authentification, changements, profil).", False),
    ("payment_status", "Statut de paiement et du dernier prélèvement.", False),
    ("portal_cache_check", "Cohérence du cache de l'espace abonné.", False),
    ("reactivation_eta", "Délai de réactivation du service après paiement.", False),
    ("account_validation", "Contrôles de validité du compte (IBAN, mandat, identité).", False),
    ("get_appointment_slots", "Créneaux disponibles pour un rendez-vous.", False),
    ("open_ticket", "Ouvre un ticket de support.", True),
    ("refresh_config", "Rafraîchit la configuration de la Freebox ou le profil mobile.", True),
    ("schedule_appointment", "Réserve un créneau de rendez-vous.", True),
]


def build_registry(backend: MockBackend | None = None) -> ToolRegistry:
    """Construit le registre à partir du backend simulé."""
    backend = backend or MockBackend()
    registry = ToolRegistry()
    for name, description, side_effect in _CATALOG:
        registry.register(name, getattr(backend, name), description, side_effect)
    return registry
