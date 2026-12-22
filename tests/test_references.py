import json
from pathlib import Path

import pytest

from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.references import (
    check_mapping,
    load_sr_mapping,
    reply_key,
    resolve_replies,
)
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import StandardReply, load_standard_replies

R1 = StandardReply("id-1", "RT10", "Titre un", "Texte 1", ("Fixe",))
R2 = StandardReply("id-2", None, "Titre deux", "Texte 2", ("Mobile",))


def make_diag(refs):
    return Diagnosis.model_validate(
        {
            "id": "d",
            "domain": "x",
            "title": "t",
            "entrypoint": {"summary": "s", "signals": ["a"]},
            "nodes": [
                {
                    "id": "n1",
                    "label": "l",
                    "question": "q ?",
                    "branches": [
                        {
                            "id": "n1_y",
                            "condition": "yes",
                            "next": "o",
                            "actions": [{"type": "standard_response_ref", "ref": r} for r in refs],
                        },
                        {"id": "n1_n", "condition": "no", "next": "o"},
                    ],
                }
            ],
            "outcomes": [{"id": "o", "summary": "s"}],
        }
    )


def test_cle_d_une_reponse_type():
    assert reply_key(R1) == "RT10"  # le code quand il existe
    assert reply_key(R2) == "id-2"  # sinon l'identifiant interne


def test_resolution_dans_l_ordre_et_cles_inconnues_ignorees():
    mapping = {"SR_A": ("id-2", "RT10", "INCONNU")}
    assert resolve_replies("SR_A", mapping, [R1, R2]) == [R2, R1]


def test_reference_sans_correspondance():
    assert resolve_replies("SR_X", {"SR_X": ()}, [R1]) == []
    assert resolve_replies("SR_Y", {}, [R1]) == []


def test_table_coherente():
    assert check_mapping({"SR_A": ("RT10",), "SR_B": ()}, [make_diag(["SR_A", "SR_B"])], [R1]) == []


def test_incoherences_detectees():
    mapping = {"SR_A": ("RT10",), "SR_C": ("RT99",)}
    problems = check_mapping(mapping, [make_diag(["SR_A", "SR_B"])], [R1])
    assert problems == [
        "SR_B : absente de la table",
        "SR_C : utilisée par aucun arbre",
        "SR_C : réponse type inconnue 'RT99'",
    ]


def test_chargement_du_fichier(tmp_path):
    path = tmp_path / "sr.json"
    path.write_text(
        json.dumps({"SR_A": {"replies": ["RT10", "id-2"], "comment": "c"}, "SR_B": {"replies": []}}),
        encoding="utf-8",
    )
    assert load_sr_mapping(path) == {"SR_A": ("RT10", "id-2"), "SR_B": ()}


FILES = [Path("data/flows/diagnoses.json"), Path("data/flows/sr_mapping.json"),
         Path("data/prod_knowledge.sqlite3")]


@pytest.mark.skipif(not all(f.exists() for f in FILES), reason="données Free ou table absentes")
def test_table_sr_complete_sur_les_vraies_donnees():
    problems = check_mapping(load_sr_mapping(), load_diagnoses(), load_standard_replies())
    assert problems == []
