from free_assistant.agent import Assistant, format_data
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import Article, StandardReply
from free_assistant.knowledge.retriever import KnowledgeBase
from free_assistant.tools.mock_backend import MockBackend
from free_assistant.tools.registry import build_registry

ARTICLES = [
    Article("1", "Désactiver le Wi-Fi du Player", "Appuyez sur Maison", ("Freebox Révolution",), ("u1",)),
    Article("2", "Changer de forfait mobile", "Rendez-vous sur votre espace", ("Mobile Free",), ("u2",)),
    Article("3", "Comprendre votre facture", "Le détail des prélèvements", ("Facturation",), ("u3",)),
    Article("4", "Activer la VoLTE", "Réglages du téléphone", ("Mobile Free",), ("u4",)),
    Article("5", "Redémarrer la Freebox", "Débranchez puis rebranchez", ("Toutes Freebox",), ("u5",)),
    Article("6", "Régler le code PIN", "Depuis les paramètres de la SIM", ("Mobile Free",), ("u6",)),
]
REPLIES = [
    StandardReply("a", "RT101", "Désactiver la Wi-Fi du Player TV", "Texte complet de RT101", ("Fixe",)),
    StandardReply("b", None, "Demande de renvoi du code PUK", "Texte PUK", ("Mobile",)),
    StandardReply("c", "RT300", "Facture impayée", "Texte facture", ("Fixe",)),
    StandardReply("d", None, "Activation Disney+", "Depuis la TV", ("Fixe",)),
    StandardReply("e", None, "Migration vers une eSIM", "Depuis votre espace", ("Mobile",)),
    StandardReply("f", "RT10", "Doublon CPL", "Texte CPL", ("Fixe",)),
]
DIAG = Diagnosis.model_validate(
    {
        "id": "d",
        "domain": "ligne_fixe",
        "title": "Ligne fixe : baisse de débit",
        "entrypoint": {"summary": "s", "signals": ["Débit nettement inférieur"]},
        "nodes": [
            {
                "id": "n1",
                "label": "l",
                "question": "La ligne est-elle instable ?",
                "branches": [
                    {
                        "id": "n1_y",
                        "condition": "yes",
                        "next": "o_a",
                        "actions": [
                            {"type": "tool_call", "tool": "line_metrics",
                             "params": {"metrics": ["sync_events"]}},
                            {"type": "standard_response_ref", "ref": "SR_X"},
                        ],
                    },
                    {
                        "id": "n1_n",
                        "condition": "no",
                        "next": "o_b",
                        "actions": [
                            {"type": "tool_call", "tool": "open_ticket", "params": {"category": "c"}}
                        ],
                    },
                ],
            }
        ],
        "outcomes": [
            {"id": "o_a", "summary": "Problème de ligne", "resolution_hints": ["Surveiller 24h"]},
            {"id": "o_b", "summary": "Boucle locale"},
        ],
    }
)


def other_diag(diag_id, domain, title, signal):
    return Diagnosis.model_validate(
        {
            "id": diag_id,
            "domain": domain,
            "title": title,
            "entrypoint": {"summary": "s", "signals": [signal]},
            "nodes": [
                {
                    "id": f"{diag_id}_n",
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


# trois arbres : avec un seul document, BM25 donnerait un poids nul à tous les mots
DIAGS = [
    DIAG,
    other_diag("m", "mobile", "Mobile : appels coupés", "Appels interrompus"),
    other_diag("b", "facturation_et_compte", "Compte : prélèvement rejeté", "Paiement rejeté"),
]


def make():
    backend = MockBackend()
    kb = KnowledgeBase(ARTICLES, REPLIES, DIAGS)
    return Assistant(kb, build_registry(backend), {"SR_X": ("RT10",)}), backend


def text(lines):
    return "\n".join(lines)


def test_demande_de_connaissance():
    assistant, _ = make()
    out = text(assistant.handle("désactiver le wifi du player"))
    assert "[RT101]" in out and "Articles" in out


def test_voir_affiche_le_texte_complet():
    assistant, _ = make()
    assistant.handle("désactiver le wifi du player")
    assert "Texte complet de RT101" in text(assistant.handle("/voir 1"))
    assert "Aucune réponse n° 9" in text(assistant.handle("/voir 9"))


def test_un_arbre_est_propose_puis_lance():
    assistant, _ = make()
    assistant.handle("/sub S-FIX-001")
    assert "Le lancer ?" in text(assistant.handle("ma box n'a plus internet"))
    assert "La ligne est-elle instable ?" in text(assistant.handle("oui"))


def test_sans_abonne_la_proposition_attend():
    assistant, _ = make()
    assistant.handle("ma box n'a plus internet")
    assert "/sub" in text(assistant.handle("oui"))
    assert assistant.proposed is not None
    assistant.handle("/sub S-FIX-001")
    assert "La ligne est-elle instable ?" in text(assistant.handle("oui"))


def test_refus_de_la_proposition():
    assistant, _ = make()
    assistant.handle("ma box n'a plus internet")
    assert "non lancé" in text(assistant.handle("non"))
    assert assistant.proposed is None


def test_une_nouvelle_demande_remplace_la_proposition():
    assistant, _ = make()
    assistant.handle("ma box n'a plus internet")
    out = text(assistant.handle("activation disney+"))
    assert "Disney+" in out


def test_diagnostic_complet_avec_confirmation_du_ticket():
    assistant, backend = make()
    assistant.handle("/sub S-FIX-001")
    assistant.handle("/diag d")
    out = text(assistant.handle("non"))
    assert "Action à confirmer : open_ticket" in out
    assert backend.tickets == ()
    out = text(assistant.handle("oui"))
    assert "TCK-000001" in out and "Diagnostic terminé" in out
    assert assistant.session is None


def test_refus_de_l_action():
    assistant, backend = make()
    assistant.handle("/sub S-FIX-001")
    assistant.handle("/diag d")
    assistant.handle("non")
    assert "abandonnée" in text(assistant.handle("non"))
    assert backend.tickets == ()


def test_conclusion_et_reponse_type_resolue():
    assistant, _ = make()
    assistant.handle("/sub S-FIX-001")
    assistant.handle("/diag d")
    out = text(assistant.handle("oui"))
    assert "sync_events=4" in out
    assert "[RT10] Doublon CPL" in out
    assert "Conclusion : Problème de ligne" in out and "Surveiller 24h" in out
    assert "Texte CPL" in text(assistant.handle("/voir 1"))


def test_reponse_ambigue_pendant_un_diagnostic():
    assistant, _ = make()
    assistant.handle("/sub S-FIX-001")
    assistant.handle("/diag d")
    assert "oui ou non" in text(assistant.handle("bof"))
    assert assistant.session is not None


def test_back_reset_et_commande_inconnue():
    assistant, _ = make()
    assert "Aucun diagnostic" in text(assistant.handle("/back"))
    assistant.handle("/sub S-FIX-001")
    assistant.handle("/diag d")
    assert "Rien à annuler" in text(assistant.handle("/back"))
    assistant.handle("/reset")
    assert assistant.session is None
    assert "Commande inconnue" in text(assistant.handle("/xyz"))


def test_abonne_et_arbre_inconnus():
    assistant, _ = make()
    assert "Abonné inconnu" in text(assistant.handle("/sub S-NOPE"))
    assistant.handle("/sub S-FIX-001")
    assert "Arbre inconnu" in text(assistant.handle("/diag zzz"))


def test_le_profil_filtre_puis_se_replie_sans_filtre():
    assistant, _ = make()
    assistant.handle("/sub S-MOB-001")  # profil mobile : tags de réponse « Mobile »
    out = text(assistant.handle("désactiver le wifi du player"))
    assert "[RT101]" in out  # aucun résultat mobile : repli sans filtre
    out = text(assistant.handle("code PUK"))
    assert "adaptés à l'offre" in out


def test_format_data():
    assert format_data({"a": 1, "b": [1, 2], "c": {"d": "x"}}) == "a=1, b=[1, 2], c=d=x"
    assert format_data([{"x": 1}, {"x": 2}]) == "2 entrées"
