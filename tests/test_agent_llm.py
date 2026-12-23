"""Agent avec faux LLM et actions en langage naturel (aucune donnée Free, aucun réseau)."""

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from free_assistant.actions import detect_action, match_slots
from free_assistant.agent import Assistant
from free_assistant.flows.engine import parse_answer
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import Article, StandardReply
from free_assistant.knowledge.retriever import KnowledgeBase
from free_assistant.llm.client import Answer, LLMError, OllamaClient, default_client
from free_assistant.tools.mock_backend import MockBackend
from free_assistant.tools.registry import build_registry


class FakeLLM:
    name = "faux"

    def __init__(self, code="recherche", answer=None):
        self.code, self.result, self.documents = code, answer, ""

    def choose(self, instructions, request, options):
        if isinstance(self.code, Exception):
            raise self.code
        return self.code

    def answer(self, request, documents, ids):
        self.documents = documents
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _tree(ident="diag_fixed_001", domain="ligne_fixe", title="Baisse de débit") -> Diagnosis:
    def branch(cond, tool):
        return {"id": cond, "condition": cond, "next": "fin",
                "actions": [{"type": "tool_call", "tool": tool, "params": {}}]}

    return Diagnosis.model_validate({
        "id": ident, "domain": domain, "title": title,
        "entrypoint": {"summary": title, "signals": [title]},
        "nodes": [{"id": "fixed_n1", "label": "n1", "question": "Ligne instable ?",
                   "branches": [branch("yes", "line_metrics"), branch("no", "speedtest_history")]}],
        "outcomes": [{"id": "fin", "summary": "fini"}],
    })


def _assistant(llm=None, sub="S-FIX-001"):
    replies = [StandardReply(str(i), f"RT{i}", t, f"texte {t}", ("Fixe",))
               for i, t in enumerate(["voyant rouge freebox", "facture", "netflix", "sim"], 1)]
    articles = [Article(str(i), t, f"contenu {t}", ("Toutes Freebox",), (f"http://x/{i}",))
                for i, t in enumerate(["voyant du server", "colis", "wifi", "chaînes"], 1)]
    backend = MockBackend()
    trees = [_tree(), _tree("m", "mobile", "Appels coupés"),
             _tree("b", "facturation_et_compte", "Service suspendu")]
    bot = Assistant(KnowledgeBase(articles, replies, trees), build_registry(backend), {}, llm)
    bot.start(sub)
    return bot, backend


def _text(lines):
    return "\n".join(lines)


def test_reponse_sourcee():
    bot, _ = _assistant(FakeLLM(answer=Answer(source_ids=["RT1"], answer="Redémarrer.")))
    out = _text(bot.handle("voyant rouge freebox"))
    assert "texte voyant rouge freebox" in out and "Redémarrer." not in out
    assert "[RT1]" in out and bot.proposed is None


def test_article_resume_par_le_llm():
    bot, _ = _assistant(FakeLLM(answer=Answer(source_ids=["article-1"], answer="Redémarrer.")))
    assert "Redémarrer." in _text(bot.handle("voyant rouge freebox"))


def test_reponse_sans_source_valable_masquee():
    bot, _ = _assistant(FakeLLM(answer=Answer(source_ids=["RT999"], answer="Inventé.")))
    out = _text(bot.handle("voyant rouge freebox"))
    assert "Inventé." not in out and "Aucune source fiable" in out


def test_panne_pendant_la_redaction():
    bot, _ = _assistant(FakeLLM(answer=LLMError("Timeout")))
    out = _text(bot.handle("voyant rouge freebox"))
    assert "LLM indisponible" in out and "[RT1]" in out


def test_llm_choisit_un_arbre():
    bot, _ = _assistant(FakeLLM("m"))
    bot.handle("il ne capte rien")
    assert bot.proposed.id == "m"


def test_une_question_ne_declenche_pas_d_action():
    bot, _ = _assistant(FakeLLM("open_ticket", Answer(source_ids=[], answer=None)))
    bot.handle("où suivre mon dossier facture ?")
    assert bot.action is None


def test_panne_du_llm_repli_sur_les_regles():
    bot, _ = _assistant(FakeLLM(LLMError("Timeout")))
    out = _text(bot.handle("ma freebox a un debit lent"))
    assert "LLM indisponible" in out and bot.proposed.id == "diag_fixed_001"


def test_identifiant_abonne_non_transmis():
    llm = FakeLLM(answer=Answer(source_ids=[], answer=None))
    bot, _ = _assistant(llm)
    bot.handle("voyant rouge")
    assert llm.documents and "S-FIX-001" not in llm.documents


@pytest.mark.parametrize(("llm", "text"), [
    (None, "prends un RDV technicien mardi matin"),
    (FakeLLM("schedule_appointment"), "il veut qu'on passe mardi matin"),
])
def test_rendez_vous_confirme(llm, text):
    bot, backend = _assistant(llm)
    assert "confirmer" in _text(bot.handle(text))
    assert len(backend._appointments) == 0
    bot.handle("oui")
    assert backend._appointments[0]["slot"] == "2027-01-05 08:00-12:00"


def test_rendez_vous_choix_puis_refus():
    bot, backend = _assistant()
    assert "1. lundi" in _text(bot.handle("planifie un rendez-vous"))
    assert "entre 1 et 4" in _text(bot.handle("9"))
    bot.handle("2")
    bot.handle("non")
    assert backend._appointments == [] and bot.action is None


def test_changer_d_abonne_annule_l_action():
    bot, _ = _assistant()
    bot.handle("ouvre un ticket")
    bot.handle("/sub S-FIX-002")
    assert bot.action is None


def test_action_sans_abonne():
    bot, _ = _assistant(sub=None)
    for t in ("ping la box", "prends un rdv", "ouvre un ticket"):
        assert "/sub" in _text(bot.handle(t))


def test_commande_outil_et_reprise_du_diagnostic():
    bot, _ = _assistant()
    bot.handle("/diag diag_fixed_001")
    out = _text(bot.handle("/outil speedtest_history days=2"))
    assert "sur 2 tests" in out and "Ligne instable ?" in out
    assert "invalide" in _text(bot.handle("/outil speedtest_history days=x"))


def test_mesures_avant_question_et_contradiction():
    bot, _ = _assistant()
    assert "sync_events=4" in _text(bot.handle("/diag diag_fixed_001"))
    assert "ATTENTION : 4 désynchronisations" in _text(bot.handle("non"))
    bot, _ = _assistant()
    bot.handle("/diag diag_fixed_001")
    assert "ATTENTION" not in _text(bot.handle("oui"))


def test_detection_et_creneaux():
    assert detect_action("Comment prendre un rendez-vous ?") is None
    assert detect_action("la box n'a plus internet") is None
    assert detect_action("rafraîchis la config") == "refresh_config"
    assert match_slots("mercredi après-midi", ["2027-01-06 13:00-17:00", "2027-01-05 08:00-12:00"]) == [
        "2027-01-06 13:00-17:00"]


def test_n_apostrophe_n_est_pas_non():
    assert parse_answer("n'a plus de wifi") is None and parse_answer("n’a plus") is None
    assert parse_answer("n") == "no" and parse_answer("non merci") == "no"


@pytest.fixture
def ollama(monkeypatch):
    """Faux serveur Ollama : même API HTTP, réponses choisies par le test."""
    state = {"content": "", "request": None}

    class Handler(BaseHTTPRequestHandler):
        def _send(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            self._send({"models": [{"name": "qwen2.5:3b"}]})

        def do_POST(self):
            state["request"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self._send({"message": {"content": state["content"]}})

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_HOST", f"127.0.0.1:{server.server_port}")
    monkeypatch.delenv("FREE_ASSISTANT_MODEL", raising=False)
    yield state
    server.shutdown()


def test_ollama_choix_dans_une_liste_fermee(ollama):
    client = default_client()
    ollama["content"] = '{"code": "a"}'
    assert client.choose("i", "d", ["a", "b"]) == "a"
    assert ollama["request"]["format"]["properties"]["code"]["enum"] == ["a", "b"]
    for bad in ('{"code": "z"}', '{"co', "[]"):
        ollama["content"] = bad
        with pytest.raises(LLMError):
            client.choose("i", "d", ["a", "b"])


def test_ollama_reponse(ollama):
    ollama["content"] = '{"source_ids": ["RT1"], "answer": "ok"}'
    assert OllamaClient().answer("d", "docs", ["RT1"]).answer == "ok"
    ollama["content"] = '{"source_ids": ["RT'
    with pytest.raises(LLMError):
        OllamaClient().answer("d", "docs", ["RT1"])


def test_ollama_modele_absent_ou_arrete(ollama, monkeypatch, capsys):
    monkeypatch.setenv("FREE_ASSISTANT_MODEL", "autre:1b")
    assert default_client() is None and "ollama pull autre:1b" in capsys.readouterr().err
    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:1")
    assert default_client() is None
