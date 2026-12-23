"""Profils des abonnés fictifs : offre et tags servant à filtrer les recherches."""

from __future__ import annotations

from dataclasses import dataclass

from free_assistant.tools.mock_data import SUBSCRIBERS


@dataclass(frozen=True)
class Profile:
    subscriber_id: str
    offer: str
    article_tags: tuple[str, ...]  # tags de la table `assistance`
    reply_tags: tuple[str, ...]  # tags de la table `rt` (Fixe ou Mobile)


PROFILES: dict[str, Profile] = {
    "S-FIX-001": Profile("S-FIX-001", "Freebox Révolution (ADSL)",
                         ("Freebox Révolution", "Toutes Freebox"), ("Fixe",)),
    "S-FIX-002": Profile("S-FIX-002", "Freebox Pop (fibre)",
                         ("Freebox Pop", "Toutes Freebox"), ("Fixe",)),
    "S-MOB-001": Profile("S-MOB-001", "Forfait Free 5G",
                         ("Mobile Free", "Forfait Free", "Tous forfaits mobiles"), ("Mobile",)),
    "S-BIL-001": Profile("S-BIL-001", "Freebox Pop et forfait mobile", (), ()),
}


def get_profile(subscriber_id: str | None) -> Profile | None:
    return PROFILES.get(subscriber_id) if subscriber_id else None


def list_subscribers() -> dict[str, str]:
    """Identifiant -> description, pour l'affichage de /sub."""
    return {sid: sub["label"] for sid, sub in SUBSCRIBERS.items()}
