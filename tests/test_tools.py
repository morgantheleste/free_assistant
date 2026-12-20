from pathlib import Path

import pytest

from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.schema import ToolCall
from free_assistant.tools.mock_backend import MockBackend
from free_assistant.tools.registry import build_registry

FIX, FIX_OK, MOB, BIL = "S-FIX-001", "S-FIX-002", "S-MOB-001", "S-BIL-001"


def test_seules_les_metriques_demandees_sont_renvoyees():
    res = build_registry().call(
        "line_metrics", FIX, {"window_minutes": 120, "metrics": ["sync_events", "crc_rate"]}
    )
    assert res.ok
    assert set(res.data["metrics"]) == {"sync_events", "crc_rate"}


def test_metrique_inconnue_signalee():
    res = build_registry().call("line_metrics", FIX, {"metrics": ["nope"]})
    assert res.data["metrics"] == {"unavailable": ["nope"]}


def test_scenarios_ligne_instable_et_stable():
    reg = build_registry()
    bad = reg.call("line_metrics", FIX, {"metrics": ["sync_events"]})
    good = reg.call("line_metrics", FIX_OK, {"metrics": ["sync_events"]})
    assert bad.data["metrics"]["sync_events"] > 0
    assert good.data["metrics"]["sync_events"] == 0


def test_speedtest_limite_au_nombre_de_jours():
    res = build_registry().call("speedtest_history", FIX, {"days": 3})
    assert len(res.data["tests"]) == 3


def test_abonne_inconnu():
    res = build_registry().call("line_metrics", "S-NOPE")
    assert not res.ok and "inconnu" in res.error


def test_outil_non_applicable_a_l_abonne():
    res = build_registry().call("line_metrics", MOB)
    assert not res.ok and "non applicable" in res.error


def test_outil_inconnu():
    res = build_registry().call("teleport", FIX)
    assert not res.ok and "outil inconnu" in res.error


def test_parametres_invalides():
    res = build_registry().call("line_metrics", FIX, {"bogus": 1})
    assert not res.ok and "paramètres invalides" in res.error


def test_effet_de_bord_exige_confirmation():
    backend = MockBackend()
    reg = build_registry(backend)
    res = reg.call("open_ticket", FIX, {"category": "access_line_instability"})
    assert not res.ok and res.needs_confirmation
    assert backend.tickets == ()


def test_tickets_numerotes_apres_confirmation():
    backend = MockBackend()
    reg = build_registry(backend)
    first = reg.call("open_ticket", FIX, {"category": "c"}, confirmed=True)
    second = reg.call("open_ticket", BIL, {"category": "c"}, confirmed=True)
    assert first.data["ticket_id"] == "TCK-000001"
    assert second.data["ticket_id"] == "TCK-000002"
    assert len(backend.tickets) == 2


def test_priorite_de_ticket_invalide():
    res = build_registry().call(
        "open_ticket", FIX, {"category": "c", "priority": "urgent!!"}, confirmed=True
    )
    assert not res.ok and "priorité invalide" in res.error


def test_panne_simulee():
    reg = build_registry(MockBackend(failure_rate=1.0))
    res = reg.call("line_metrics", FIX)
    assert not res.ok and "délai dépassé" in res.error


def test_rendez_vous_reserve_puis_indisponible():
    reg = build_registry()
    kind = "intervention_technicien"
    slot = reg.call("get_appointment_slots", FIX, {"kind": kind}).data["slots"][0]

    booked = reg.call("schedule_appointment", FIX, {"kind": kind, "slot": slot}, confirmed=True)
    assert booked.ok and booked.data["slot"] == slot

    remaining = reg.call("get_appointment_slots", FIX, {"kind": kind}).data["slots"]
    assert slot not in remaining
    again = reg.call("schedule_appointment", FIX, {"kind": kind, "slot": slot}, confirmed=True)
    assert not again.ok and "indisponible" in again.error


def test_refresh_config_cible_coherente_avec_l_abonnement():
    reg = build_registry()
    assert reg.call("refresh_config", FIX, {"target": "freebox"}, confirmed=True).ok
    assert not reg.call("refresh_config", FIX, {"target": "mobile_profile"}, confirmed=True).ok


REAL = Path("data/flows/diagnoses.json")


@pytest.mark.skipif(not REAL.exists(), reason="diagnoses.json absent (non versionné)")
def test_tous_les_outils_des_arbres_sont_implementes():
    reg = build_registry()
    for diag in load_diagnoses(REAL):
        for _node, branch, action in diag.iter_actions():
            if isinstance(action, ToolCall):
                assert reg.validate(action.tool, action.params) is None, (
                    f"{branch.id} : {action.tool}"
                )
