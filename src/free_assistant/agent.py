"""Assistant : interprète la phrase du conseiller et orchestre recherche, diagnostic et outils.

Version hors ligne : le routage repose sur des règles (commandes, oui/non, recherche BM25).
Un LLM pourra s'y brancher plus tard sans toucher au moteur de diagnostic.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from free_assistant.flows.engine import FlowSession, StepReport, parse_answer
from free_assistant.flows.references import load_sr_mapping
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import StandardReply
from free_assistant.knowledge.retriever import KnowledgeBase
from free_assistant.tools.profiles import get_profile, list_subscribers
from free_assistant.tools.registry import ToolRegistry, build_registry

HELP = [
    "Écrivez la demande de l'abonné en langage naturel : je cherche les réponses types et les",
    "articles, et je propose un diagnostic guidé quand un arbre correspond.",
    "  /sub [ID]  choisir l'abonné (sans ID : liste)      /flows  liste des arbres",
    "  /diag ID   lancer un arbre                          /voir N  texte complet de la réponse n° N",
    "  /back      question précédente                      /reset   abandonner le diagnostic",
    "  /quit      quitter",
]


def format_data(value: Any) -> str:
    """Met en forme le résultat d'un outil sur une ligne lisible."""
    if isinstance(value, dict):
        return ", ".join(f"{k}={format_data(v)}" for k, v in value.items())
    if isinstance(value, list):
        if value and all(isinstance(v, dict) for v in value):
            return f"{len(value)} entrées"
        return "[" + ", ".join(format_data(v) for v in value) + "]"
    return str(value)


def _key(reply: StandardReply) -> str:
    return reply.code or reply.id


class Assistant:
    def __init__(self, kb: KnowledgeBase, registry: ToolRegistry, mapping: dict) -> None:
        self.kb = kb
        self.registry = registry
        self.mapping = mapping
        self.subscriber_id: str | None = None
        self.session: FlowSession | None = None
        self.proposed: Diagnosis | None = None  # arbre proposé, en attente de oui/non
        self.last_replies: list[StandardReply] = []

    @classmethod
    def from_files(cls) -> Assistant:
        return cls(KnowledgeBase.from_files(), build_registry(), load_sr_mapping())

    def start(self, subscriber: str | None = None) -> list[str]:
        lines = ["Assistant support Free. Tapez /help pour l'aide."]
        if subscriber:
            lines += self._set_subscriber(subscriber)
        return lines

    # --- point d'entrée -------------------------------------------------------
    def handle(self, text: str) -> list[str]:
        text = text.strip()
        if not text:
            return []
        if text.startswith("/"):
            return self._command(text)
        if self.session and self.session.pending:
            return self._confirm(text)
        if self.proposed:
            return self._start_or_decline(text)
        if self.session and not self.session.finished:
            return self._answer(text)
        return self._new_request(text)

    # --- commandes ------------------------------------------------------------
    def _command(self, text: str) -> list[str]:
        cmd, _, arg = text.partition(" ")
        cmd, arg = cmd.lower(), arg.strip()
        if cmd == "/help":
            return list(HELP)
        if cmd == "/sub":
            return self._set_subscriber(arg) if arg else self._list_subscribers()
        if cmd == "/flows":
            return [f"{d.id} : {d.title}" for d in self.kb.diagnoses]
        if cmd == "/diag":
            return self._start(arg)
        if cmd == "/voir":
            return self._show_reply(arg)
        if cmd == "/back":
            return self._back()
        if cmd == "/reset":
            self.session = self.proposed = None
            return ["Diagnostic abandonné."]
        return [f"Commande inconnue : {cmd}. Tapez /help."]

    def _set_subscriber(self, sub_id: str) -> list[str]:
        profile = get_profile(sub_id)
        if profile is None:
            return [f"Abonné inconnu : {sub_id}. Tapez /sub pour la liste."]
        self.subscriber_id = sub_id
        self.session = None  # un diagnostic en cours appartenait à l'abonné précédent
        return [f"Abonné {sub_id} : {profile.offer}"]

    def _list_subscribers(self) -> list[str]:
        return [f"{sid} : {label}" for sid, label in list_subscribers().items()]

    def _show_reply(self, arg: str) -> list[str]:
        if not arg.isdigit() or not 1 <= int(arg) <= len(self.last_replies):
            return [f"Aucune réponse n° {arg or '?'} : lancez d'abord une recherche."]
        reply = self.last_replies[int(arg) - 1]
        return [f"[{_key(reply)}] {reply.title}", "", reply.answer]

    def _back(self) -> list[str]:
        if self.session is None:
            return ["Aucun diagnostic en cours."]
        if not self.session.back():
            return ["Rien à annuler."]
        return ["Retour à la question précédente."] + self._question_lines()

    # --- diagnostic ---------------------------------------------------------------
    def _start(self, diag_id: str) -> list[str]:
        diag = next((d for d in self.kb.diagnoses if d.id == diag_id), None)
        if diag is None:
            ids = ", ".join(d.id for d in self.kb.diagnoses)
            return [f"Arbre inconnu : {diag_id or '?'}. Disponibles : {ids}"]
        if self.subscriber_id is None:
            self.proposed = diag
            return ["Choisissez d'abord un abonné (/sub ID), puis répondez oui pour lancer le diagnostic."]
        self.proposed = None
        self.last_replies = []
        self.session = FlowSession(
            diag, self.registry, self.subscriber_id, self.mapping, self.kb.replies
        )
        return [f"Diagnostic : {diag.title}"] + self._question_lines()

    def _question_lines(self) -> list[str]:
        node = self.session.current_node
        return ["", node.question, "(oui / non)"]

    def _start_or_decline(self, text: str) -> list[str]:
        answer = parse_answer(text)
        if answer is None:  # nouvelle demande : on abandonne la proposition
            self.proposed = None
            return self._new_request(text)
        diag = self.proposed
        if answer == "no":
            self.proposed = None
            return ["Diagnostic non lancé."]
        return self._start(diag.id)

    def _answer(self, text: str) -> list[str]:
        answer = parse_answer(text)
        if answer is None:
            return ["Je n'ai pas compris : répondez par oui ou non (ou /back, /reset)."]
        report = self.session.answer(answer)
        return self._render(report) + self._after_step()

    def _confirm(self, text: str) -> list[str]:
        tool, params = self.session.pending[0]
        answer = parse_answer(text)
        if answer is None:
            return [f"Action en attente : {tool} {params}", "Répondez oui pour l'exécuter, non pour l'abandonner."]
        if answer == "yes":
            result = self.session.confirm(tool)
            lines = [f"Action exécutée : {tool} -> {format_data(result.data)}"] if result.ok else [
                f"Échec de {tool} : {result.error}"
            ]
        else:
            self.session.decline(tool)
            lines = [f"Action abandonnée : {tool}"]
        return lines + self._after_step()

    def _after_step(self) -> list[str]:
        if self.session.pending:
            tool, params = self.session.pending[0]
            return ["", f"Action à confirmer : {tool} {params}", "L'exécuter ? (oui / non)"]
        if self.session.finished:
            self.session = None
            return ["", "Diagnostic terminé."]
        return self._question_lines()

    def _render(self, report: StepReport) -> list[str]:
        lines: list[str] = []
        for result in report.tool_results:
            if result.needs_confirmation:
                continue  # annoncée plus bas
            lines.append(f"  [{result.tool}] " + (format_data(result.data) if result.ok else f"ERREUR : {result.error}"))
        lines += [f"  Consigne : {note}" for note in report.notes]
        for ref in report.references:
            if not ref.replies:
                lines.append("  (aucune réponse type équivalente : suivre la consigne)")
            for reply in ref.replies:
                self.last_replies.append(reply)
                n = len(self.last_replies)
                lines.append(f"  Réponse type n° {n} : [{_key(reply)}] {reply.title}  (/voir {n})")
        if report.expected_evidence:
            lines.append("  À observer : " + " ; ".join(report.expected_evidence))
        if report.outcome:
            lines += ["", f"Conclusion : {report.outcome.summary}"]
            lines += [f"  - {hint}" for hint in report.outcome.resolution_hints]
        return lines

    # --- demande libre ------------------------------------------------------------
    @staticmethod
    def _search(search: Callable, text: str, tags: tuple[str, ...]) -> tuple[list, bool]:
        """Recherche filtrée par le profil de l'abonné, avec repli sans filtre."""
        if tags:
            found = search(text, 3, tags)
            if found:
                return found, True
        return search(text, 3), False

    def _new_request(self, text: str) -> list[str]:
        profile = get_profile(self.subscriber_id)
        replies, f1 = self._search(self.kb.search_replies, text, profile.reply_tags if profile else ())
        articles, f2 = self._search(self.kb.search_articles, text, profile.article_tags if profile else ())
        self.last_replies = [r.item for r in replies]

        lines: list[str] = []
        if replies:
            lines.append("Réponses types (/voir N pour le texte complet) :")
            lines += [f"  {i}. [{_key(r.item)}] {r.item.title}" for i, r in enumerate(replies, 1)]
        if articles:
            lines.append("Articles :")
            lines += [f"  - {a.item.title} ({a.item.urls[0]})" for a in articles]
        if profile and (f1 or f2):
            lines.append(f"(résultats adaptés à l'offre : {profile.offer})")
        if not lines:
            lines.append("Aucun résultat pour cette demande : reformulez avec d'autres mots.")

        match = self.kb.select_diagnosis(text, 1)
        if match:
            self.proposed = match[0].item
            lines += ["", f"Un arbre de diagnostic semble correspondre : {self.proposed.title}",
                      "Le lancer ? (oui / non)"]
        return lines
