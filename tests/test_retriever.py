from pathlib import Path

import pytest

from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import (
    Article,
    StandardReply,
    load_articles,
    load_standard_replies,
)
from free_assistant.knowledge.retriever import BM25Index, KnowledgeBase, tokenize


# --- tokenisation ------------------------------------------------------------
def test_tokenize_accents_et_casse():
    assert tokenize("Désactiver l'Écran") == ["desactiver", "ecran"]


def test_tokenize_wifi_uniformise():
    assert tokenize("Wi-Fi") == tokenize("wifi") == tokenize("WI FI") == ["wifi"]


def test_tokenize_mots_vides():
    assert tokenize("le débit de la ligne") == ["debit", "ligne"]


def test_tokenize_pluriels():
    assert tokenize("coupures réseaux") == ["coupure", "reseau"]

def test_tokenize_ne_deforme_pas_les_mots_en_x():
    assert tokenize("Freebox réseaux lieux choix") == ["freebox", "reseau", "lieu", "choix"]


def test_tokenize_chiffres_et_codes():
    assert tokenize("5G et 4G, RT101") == ["5g", "4g", "rt101"]


# --- index BM25 --------------------------------------------------------------
DOCS = {
    "wifi": "freebox wifi coupure intermittente",
    "mobile": "forfait mobile data roaming",
    "facture": "facture prelevement rejet",
    "tv": "television chaines application",
    "esim": "migration esim activation",
    "puk": "code puk carte sim",
}


def make_index():
    return BM25Index(list(DOCS), list(DOCS.values()))


def test_le_document_pertinent_est_premier():
    results = make_index().search("coupure wifi freebox")
    assert results[0].item == "wifi"


def test_resultats_tries_par_score_decroissant():
    results = make_index().search("mobile facture wifi", k=3)
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)


def test_k_limite_le_nombre_de_resultats():
    assert len(make_index().search("mobile facture wifi", k=2)) == 2


def test_predicat_exclut_des_documents():
    results = make_index().search("coupure wifi freebox", predicate=lambda i: i != "wifi")
    assert all(r.item != "wifi" for r in results)


def test_requete_vide_ou_sans_correspondance():
    index = make_index()
    assert index.search("") == []
    assert index.search("le la les") == []  # uniquement des mots vides
    assert index.search("xyzzy") == []


def test_index_vide():
    index = BM25Index([], [])
    assert len(index) == 0
    assert index.search("wifi") == []


def test_longueurs_differentes_refusees():
    with pytest.raises(ValueError):
        BM25Index(["a"], [])


# --- base de connaissances ------------------------------------------------------
ARTICLES = [
    Article("1", "Désactiver le Wi-Fi du Player", "Appuyez sur la touche Maison", ("Télévision", "Fixe"), ("u1",)),
    Article("2", "Changer de forfait mobile", "Rendez-vous sur votre espace abonné", ("Mobile Free",), ("u2",)),
    Article("3", "Comprendre votre facture", "Le détail des prélèvements", ("Facturation",), ("u3",)),
    Article("4", "Activer la VoLTE", "Réglages du téléphone", ("Mobile Free",), ("u4",)),
    Article("5", "Redémarrer la Freebox", "Débranchez puis rebranchez", ("Fixe",), ("u5",)),
    Article("6", "Régler le code PIN", "Depuis les paramètres de la SIM", ("Mobile Free",), ("u6",)),
]
REPLIES = [
    StandardReply("a", "RT101", "Désactiver la Wi-Fi du Player TV", "Appuyez sur la touche Maison", ("Fixe",)),
    StandardReply("b", None, "Demande de renvoi du code PUK", "Rendez-vous sur votre espace", ("Mobile",)),
    StandardReply("c", "RT300", "Facture impayée", "Régularisez votre paiement", ("Fixe",)),
    StandardReply("d", None, "Activation Disney+", "Depuis la TV", ("Fixe",)),
    StandardReply("e", None, "Migration vers une eSIM", "Depuis votre espace abonné mobile", ("Mobile",)),
]


def make_diag(diag_id, domain, title, summary, signals):
    return Diagnosis.model_validate(
        {
            "id": diag_id,
            "domain": domain,
            "title": title,
            "entrypoint": {"summary": summary, "signals": signals},
            "nodes": [
                {
                    "id": f"{diag_id}_n1",
                    "label": "l",
                    "question": "q ?",
                    "branches": [
                        {"id": f"{diag_id}_y", "condition": "yes", "next": f"{diag_id}_o"},
                        {"id": f"{diag_id}_n", "condition": "no", "next": f"{diag_id}_o"},
                    ],
                }
            ],
            "outcomes": [{"id": f"{diag_id}_o", "summary": "s"}],
        }
    )


DIAGS = [
    make_diag("d_fix", "ligne_fixe", "Ligne fixe : baisse de débit", "Débit réduit", ["Micro-coupures", "Heures de pointe"]),
    make_diag("d_mob", "mobile", "Mobile : appels coupés", "Appels interrompus", ["Data instable", "Dépend du lieu"]),
    make_diag("d_bil", "facturation_et_compte", "Compte : prélèvement rejeté", "Paiement refusé", ["Service suspendu"]),
]


def make_kb():
    return KnowledgeBase(ARTICLES, REPLIES, DIAGS)


def test_recherche_d_articles():
    assert make_kb().search_articles("wifi player")[0].item.id == "1"


def test_recherche_de_reponses_types_par_code():
    assert make_kb().search_replies("RT101")[0].item.code == "RT101"

def test_les_copies_d_une_meme_reponse_ne_sont_montrees_qu_une_fois():
    texte = "Connectez-vous à votre espace pour régler la facture impayée"
    replies = [
        StandardReply("id-a", None, "Régler une facture impayée", texte, ("Mobile",)),
        StandardReply("id-b", "RT365", "Régler une facture impayée", texte, ("Mobile",)),
        StandardReply("id-c", None, "Régler une facture impayée", texte + " ", ("Mobile",)),
        StandardReply("id-d", None, "Changer de forfait", "Rendez-vous sur votre espace", ("Mobile",)),
        StandardReply("id-e", None, "Activation Disney+", "Depuis la TV", ("Fixe",)),
        StandardReply("id-f", None, "Code PUK", "Demande de renvoi", ("Mobile",)),
        StandardReply("id-g", None, "Migration eSIM", "Depuis votre espace abonné", ("Mobile",)),
        StandardReply("id-h", None, "Réglage de l'APN", "Paramètres de données", ("Mobile",)),
        StandardReply("id-i", None, "Test de la prise", "Branchez sur une autre prise", ("Fixe",)),
    ]
    results = KnowledgeBase([], replies, []).search_replies("facture impayée", k=3)
    assert len(results) == 1
    assert results[0].item.code == "RT365"  # la copie avec code est préférée


def test_filtre_par_tags_insensible_a_la_casse():
    kb = make_kb()
    results = kb.search_articles("forfait", k=5, tags=["mobile free"])
    assert [r.item.id for r in results] == ["2"]
    assert kb.search_articles("forfait", tags=["Facturation"]) == []


def test_selection_de_l_arbre():
    kb = make_kb()
    assert kb.select_diagnosis("mes appels sont coupés")[0].item.id == "d_mob"
    assert kb.select_diagnosis("prélèvement rejeté")[0].item.id == "d_bil"
    assert kb.select_diagnosis("micro-coupures le soir")[0].item.id == "d_fix"


def test_selection_par_reformulation_grace_au_lexique_de_domaine():
    kb = make_kb()
    cases = {
        "ma box n'a plus internet": "d_fix",
        "le wifi est lent le soir": "d_fix",
        "je n'arrive pas à payer ma facture": "d_bil",
        "mon forfait ne capte pas chez moi": "d_mob",
    }
    for query, expected in cases.items():
        assert kb.select_diagnosis(query)[0].item.id == expected, query


def test_requete_hors_sujet_ne_selectionne_aucun_arbre():
    assert make_kb().select_diagnosis("pizza margherita") == []


def test_base_vide():
    kb = KnowledgeBase([], [], [])
    assert kb.search_articles("wifi") == []
    assert kb.select_diagnosis("wifi") == []


# --- données réelles (ignorées si les fichiers sont absents) ---------------------
REAL_DIAG = Path("data/flows/diagnoses.json")
REAL_DB = Path("data/prod_knowledge.sqlite3")


@pytest.mark.skipif(not REAL_DIAG.exists(), reason="diagnoses.json absent (non versionné)")
def test_selection_d_arbre_sur_le_fichier_reel():
    kb = KnowledgeBase([], [], load_diagnoses(REAL_DIAG))
    cases = {
        "le débit baisse le soir avec des micro-coupures": "diag_fixed_001",
        "appels coupés et data instable selon le lieu": "diag_mobile_001",
        "prélèvement rejeté et service suspendu": "diag_billing_001",
        "ma box n'a plus internet depuis ce matin": "diag_fixed_001",
        "je n'arrive pas à payer ma facture": "diag_billing_001",
        "mon forfait ne capte pas chez moi": "diag_mobile_001",
    }
    for query, expected in cases.items():
        assert kb.select_diagnosis(query)[0].item.id == expected, query


@pytest.mark.skipif(not REAL_DB.exists(), reason="base SQLite absente (non versionnée)")
def test_base_reelle_indexable():
    kb = KnowledgeBase(load_articles(), load_standard_replies(), [])
    results = kb.search_articles("freebox wifi", k=5)
    assert 0 < len(results) <= 5
    scores = [r.score for r in results]
    assert scores == sorted(scores, reverse=True)
