from pathlib import Path

import pytest

from free_assistant.flows.engine import FlowError, FlowSession, parse_answer
from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import StandardReply
from free_assistant.tools.mock_backend import MockBackend
from free_assistant.tools.registry import build_registry

SUBSCRIBER = "S-FIX-001"
R1 = StandardReply("id-1", "RT10", "Titre un", "Texte un", ("Fixe",))

DIAG = Diagnosis.model_validate(
    {
        "id": "d",
        "domain": "x",
        "title": "t",
        "entrypoint": {"summary": "s", "signals": ["a"]},
        "nodes": [
            {
                "id": "n1",
                "label": "l1",
                "question": "Première question ?",
                "branches": [
                    {
                        "id": "n1_y",
                        "condition": "yes",
                        "next": "n2",
                        "actions": [
                            {"type": "tool_call", "tool": "line_metrics",
                             "params": {"metrics": ["sync_events"]}},
                            {"type": "advisor_note", "text": "Note un"},
                        ],
                        "expected_evidence": ["Preuve un"],
                    },
                    {
                        "id": "n1_n",
                        "condition": "no",
                        "next": "o_no",
                        "actions": [
                            {"type": "standard_response_ref", "ref": "SR_X"},
                            {"type": "standard_response_ref", "ref": "SR_VIDE"},
                            {"type": "tool_call", "tool": "open_ticket", "params": {"category": "c"}},
                        ],
                    },
                ],
            },
            {
                "id": "n2",
                "label": "l2",
                "question": "Seconde question ?",
                "branches": [
                    {"id": "n2_y", "condition": "yes", "next": "o_a"},
                    {"id": "n2_n", "condition": "no", "next": "o_b"},
                ],
            },
        ],
        "outcomes": [
            {"id": "o_a", "summary": "A"},
            {"id": "o_b", "summary": "B"},
            {"id": "o_no", "summary": "NON"},
        ],
    }
)


def make_session(backend=None):
    backend = backend or MockBackend()
    session = FlowSession(
        DIAG, build_registry(backend), SUBSCRIBER, mapping={"SR_X": ("RT10",), "SR_VIDE": ()},
        replies=[R1],
    )
    return session, backend


def test_demarrage_sur_le_premier_noeud():
    session, _ = make_session()
    assert session.current_node.id == "n1"
    assert session.current_node.question == "Première question ?"
    assert not session.finished and session.outcome is None


def test_reponse_oui_execute_la_branche_et_avance():
    session, _ = make_session()
    report = session.answer("yes")
    assert report.branch_id == "n1_y" and report.next_id == "n2"
    assert report.tool_results[0].ok
    assert report.tool_results[0].data["metrics"] == {"sync_events": 4}
    assert report.notes == ("Note un",)
    assert report.expected_evidence == ("Preuve un",)
    assert report.outcome is None
    assert session.current_node.id == "n2"


def test_parcours_jusqu_a_la_conclusion():
    session, _ = make_session()
    session.answer("yes")
    report = session.answer("no")
    assert session.finished and session.outcome.id == "o_b"
    assert report.outcome.id == "o_b"
    assert session.current_node is None
    assert [r.branch_id for r in session.history] == ["n1_y", "n2_n"]


def test_les_references_sont_resolues_avec_gestion_du_vide():
    session, _ = make_session()
    report = session.answer("no")
    resolved = {r.ref: r.replies for r in report.references}
    assert resolved["SR_X"] == (R1,)
    assert resolved["SR_VIDE"] == ()


def test_une_action_a_effet_de_bord_attend_la_confirmation():
    session, backend = make_session()
    report = session.answer("no")
    ticket_result = report.tool_results[0]
    assert ticket_result.needs_confirmation and not ticket_result.ok
    assert backend.tickets == ()
    assert session.pending == (("open_ticket", {"category": "c"}),)


def test_confirmation_cree_le_ticket():
    session, backend = make_session()
    session.answer("no")
    result = session.confirm("open_ticket")
    assert result.ok and result.data["ticket_id"] == "TCK-000001"
    assert len(backend.tickets) == 1
    assert session.pending == () and session.executed == (result,)


def test_refus_abandonne_l_action_sans_l_executer():
    session, backend = make_session()
    session.answer("no")
    session.decline("open_ticket")
    assert session.pending == () and backend.tickets == ()


def test_confirmation_sans_action_en_attente():
    session, _ = make_session()
    with pytest.raises(FlowError):
        session.confirm("open_ticket")
    with pytest.raises(FlowError):
        session.decline("open_ticket")


def test_impossible_de_repondre_apres_la_fin():
    session, _ = make_session()
    session.answer("no")
    assert session.finished
    with pytest.raises(FlowError):
        session.answer("yes")


def test_reponse_invalide():
    session, _ = make_session()
    with pytest.raises(ValueError):
        session.answer("peut-etre")


def test_retour_en_arriere():
    session, _ = make_session()
    assert session.back() is False  # rien à annuler au départ
    session.answer("yes")
    assert session.back() is True
    assert session.current_node.id == "n1" and session.history == ()


def test_retour_depuis_la_fin_et_abandon_des_actions_en_attente():
    session, _ = make_session()
    session.answer("no")  # conclusion + ticket en attente
    assert session.finished and session.pending
    assert session.back() is True
    assert not session.finished and session.current_node.id == "n1"
    assert session.pending == ()


def test_retour_depuis_la_fin_apres_deux_reponses():
    session, _ = make_session()
    session.answer("yes")
    session.answer("yes")
    assert session.finished
    assert session.back() is True
    assert session.current_node.id == "n2"


def test_analyse_des_reponses_libres():
    assert parse_answer("Oui, il y a des désynchros") == "yes"
    assert parse_answer("  non pas du tout") == "no"
    assert parse_answer("Ouais") == "yes"
    assert parse_answer("peut-être") is None
    assert parse_answer("") is None
    assert parse_answer("???") is None


REAL = Path("data/flows/diagnoses.json")


@pytest.mark.skipif(not REAL.exists(), reason="diagnoses.json absent (non versionné)")
def test_parcours_de_l_arbre_ligne_fixe_sur_le_fichier_reel():
    diag = next(d for d in load_diagnoses(REAL) if d.id == "diag_fixed_001")
    session = FlowSession(diag, build_registry(), SUBSCRIBER)
    session.answer("yes")
    assert session.current_node.id == "fixed_n2"
    session.answer("no")
    assert session.outcome.id == "fixed_outcome_provider_issue"
    assert session.pending == (
        ("open_ticket", {"category": "access_line_instability", "priority": "normal"}),
    )


@pytest.mark.skipif(not REAL.exists(), reason="diagnoses.json absent (non versionné)")
def test_tous_les_chemins_de_chaque_arbre_aboutissent_a_une_conclusion():
    for diag in load_diagnoses(REAL):
        paths = [[]]
        finished_paths = []
        while paths:
            answers = paths.pop()
            session = FlowSession(diag, build_registry(), SUBSCRIBER)
            for answer in answers:
                session.answer(answer)
            if session.finished:
                finished_paths.append(answers)
            else:
                paths.extend([answers + ["yes"], answers + ["no"]])
        assert finished_paths, diag.id
        assert all(len(p) <= len(diag.nodes) for p in finished_paths), diag.id
