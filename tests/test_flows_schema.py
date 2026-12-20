import copy
from pathlib import Path

import pytest
from pydantic import ValidationError

from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.schema import Diagnosis

BASE = {
    "id": "d1",
    "domain": "test",
    "title": "Test",
    "entrypoint": {"summary": "s", "signals": ["a"]},
    "nodes": [
        {
            "id": "n1",
            "label": "l",
            "question": "q ?",
            "branches": [
                {
                    "id": "n1_yes",
                    "condition": "yes",
                    "next": "n2",
                    "actions": [{"type": "advisor_note", "text": "t"}],
                    "expected_evidence": ["e"],
                },
                {"id": "n1_no", "condition": "no", "next": "o_a"},
            ],
        },
        {
            "id": "n2",
            "label": "l",
            "question": "q ?",
            "branches": [
                {
                    "id": "n2_yes",
                    "condition": "yes",
                    "next": "o_a",
                    "actions": [{"type": "tool_call", "tool": "t", "params": {"x": 1}}],
                },
                {"id": "n2_no", "condition": "no", "next": "o_b"},
            ],
        },
    ],
    "outcomes": [{"id": "o_a", "summary": "A"}, {"id": "o_b", "summary": "B"}],
}


def make():
    return copy.deepcopy(BASE)


def test_arbre_valide():
    diag = Diagnosis.model_validate(make())
    assert diag.start_node_id == "n1"
    assert diag.get_node("n2").branch("no").next == "o_b"
    assert diag.get_outcome("o_a").summary == "A"
    assert len(list(diag.iter_actions())) == 2


def test_next_inconnu():
    d = make()
    d["nodes"][0]["branches"][1]["next"] = "nulle_part"
    with pytest.raises(ValidationError, match="next inconnu"):
        Diagnosis.model_validate(d)


def test_identifiants_en_double():
    d = make()
    d["nodes"][1]["id"] = "n1"
    with pytest.raises(ValidationError, match="en double"):
        Diagnosis.model_validate(d)


def test_branche_manquante():
    d = make()
    d["nodes"][0]["branches"].pop()
    with pytest.raises(ValidationError, match="exactement"):
        Diagnosis.model_validate(d)


def test_element_inatteignable():
    d = make()
    d["outcomes"].append({"id": "o_c", "summary": "C"})
    with pytest.raises(ValidationError, match="inatteignables"):
        Diagnosis.model_validate(d)


def test_cycle():
    d = make()
    d["nodes"][1]["branches"][0]["next"] = "o_b"
    d["nodes"][1]["branches"][1]["next"] = "n1"
    with pytest.raises(ValidationError, match="cycle"):
        Diagnosis.model_validate(d)


def test_type_d_action_inconnu():
    d = make()
    d["nodes"][0]["branches"][0]["actions"][0] = {"type": "mystery"}
    with pytest.raises(ValidationError, match="mystery"):
        Diagnosis.model_validate(d)


def test_champ_inconnu_refuse():
    d = make()
    d["nodes"][0]["foo"] = 1
    with pytest.raises(ValidationError, match="foo"):
        Diagnosis.model_validate(d)


REAL = Path("data/flows/diagnoses.json")


@pytest.mark.skipif(not REAL.exists(), reason="diagnoses.json absent (non versionné)")
def test_fichier_reel_valide():
    diagnoses = load_diagnoses(REAL)
    assert len(diagnoses) == 3
    for diag in diagnoses:
        assert diag.start_node_id == diag.nodes[0].id
