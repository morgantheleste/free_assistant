"""Assistant : interprète la phrase du conseiller et orchestre recherche, diagnostic et outils.

Un ordre explicite est reconnu par des règles ; le reste est interprété par le LLM local s'il est
disponible, sinon par des règles. Dans tous les cas, l'agent revérifie la décision ; le code seul avance dans les arbres et exécute les outils.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from free_assistant.actions import (
    format_data,
    format_result,
    match_slots,
    parse_params,
    slot_label,
)
from free_assistant.flows.checks import contradiction
from free_assistant.flows.engine import FlowSession, StepReport, parse_answer
from free_assistant.flows.references import load_sr_mapping
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import Article, StandardReply
from free_assistant.knowledge.retriever import KnowledgeBase
from free_assistant.llm.client import LLMClient, LLMError
from free_assistant.routing import Decision, route_by_llm, route_by_rules
from free_assistant.tools.models import ToolResult
from free_assistant.tools.profiles import get_profile, list_subscribers
from free_assistant.tools.registry import ToolRegistry, build_registry

HELP = [
    "Écrivez la demande de l'abonné en langage naturel : je cherche les réponses types et les",
    "articles, et je propose un diagnostic guidé quand un arbre correspond.",
    "  /sub [ID]  choisir l'abonné (sans ID : liste)      /flows  liste des arbres",
    "  /diag ID   lancer un arbre                          /voir N  texte complet de la réponse n° N",
    "  /back      question précédente                      /reset   abandonner le diagnostic",
    "  /outils    liste des outils                         /outil NOM [param=valeur]  lancer un outil",
    "  /quit      quitter",
    "Actions en langage naturel : « prends un RDV mardi matin », « ping la box », « ouvre un ticket ».",
]

URGENT = re.compile(r"urgen|prioritaire", re.IGNORECASE)
LLM_CANDIDATES = 4  # documents de chaque type soumis au LLM
EXCERPT = 900  # caractères par document (médiane des articles : 747)


def _key(reply: StandardReply) -> str:
    return reply.code or reply.id


class Assistant:
    def __init__(self, kb: KnowledgeBase, registry: ToolRegistry, mapping: dict,
                 llm: LLMClient | None = None) -> None:
        self.kb = kb
        self.registry = registry
        self.mapping = mapping
        self.subscriber_id: str | None = None
        self.session: FlowSession | None = None
        self.proposed: Diagnosis | None = None  # arbre proposé, en attente de oui/non
        self.last_replies: list[StandardReply] = []
        self.llm = llm
        self.llm_error: str | None = None  # dernière panne du LLM, à signaler une fois
        self.action: tuple[str, dict[str, Any]] | None = None  # action libre à confirmer
        self.slots: list[str] = []  # créneaux affichés, en attente d'un choix
        self.slot_kind = "intervention_technicien"
        self.measures: tuple[ToolResult, ...] = ()  # relevés affichés avec la question courante

    @classmethod
    def from_files(cls, llm: LLMClient | None = None) -> Assistant:
        return cls(KnowledgeBase.from_files(), build_registry(), load_sr_mapping(), llm)

    def start(self, subscriber: str | None = None) -> list[str]:
        lines = ["Assistant support Free. Tapez /help pour l'aide."]
        if self.llm:
            lines.append(f"LLM actif : {self.llm.name}")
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
        if self.action:
            return self._confirm_action(text)
        if self.slots:
            return self._choose_slot(text)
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
        if cmd == "/outils":
            return [f"{s['name']} : {s['description']}" + (" [confirmation]" if s["side_effect"] else "")
                    for s in self.registry.specs()]
        if cmd == "/outil":
            return self._tool_command(arg)
        if cmd == "/back":
            return self._back()
        if cmd == "/reset":
            self.session = self.proposed = None
            self._clear_action()
            return ["Diagnostic abandonné."]
        return [f"Commande inconnue : {cmd}. Tapez /help."]

    def _set_subscriber(self, sub_id: str) -> list[str]:
        profile = get_profile(sub_id)
        if profile is None:
            return [f"Abonné inconnu : {sub_id}. Tapez /sub pour la liste."]
        self.subscriber_id = sub_id
        self.session = None  # un diagnostic en cours appartenait à l'abonné précédent
        self._clear_action()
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
        self._clear_action()
        self.last_replies = []
        self.session = FlowSession(
            diag, self.registry, self.subscriber_id, self.mapping, self.kb.replies
        )
        return [f"Diagnostic : {diag.title}"] + self._question_lines()

    def _question_lines(self) -> list[str]:
        node = self.session.current_node
        self.measures = self.session.measures()
        lines = [""]
        if self.measures:
            lines.append("Mesures :")
            lines += [f"  [{r.tool}] {format_result(r)}" for r in self.measures]
        return lines + [node.question, "(oui / non)"]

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
        warning = contradiction(report.node_id, report.condition, self.measures)
        if warning:
            lines.append(f"  ATTENTION : {warning}. Vérifiez, ou /back pour corriger.")
        for result in report.tool_results:
            if result.needs_confirmation or result in self.measures:
                continue  # annoncée plus bas, ou déjà affichée avec la question
            lines.append(f"  [{result.tool}] {format_result(result)}")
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
    def _search(search: Callable, text: str, tags: tuple[str, ...],
                k: int) -> tuple[list, bool]:
        """Recherche filtrée par le profil de l'abonné, avec repli sans filtre."""
        if tags:
            found = search(text, k, tags)
            if found:
                return found, True
        return search(text, k), False

    def _candidates(self, text: str, k: int) -> tuple[list[StandardReply], list[Article], bool]:
        profile = get_profile(self.subscriber_id)
        replies, f1 = self._search(
            self.kb.search_replies, text, profile.reply_tags if profile else (), k
        )
        articles, f2 = self._search(
            self.kb.search_articles, text, profile.article_tags if profile else (), k
        )
        return [r.item for r in replies], [a.item for a in articles], f1 or f2

    def decide(self, text: str) -> Decision:
        """Oriente une demande libre : LLM si disponible, règles sinon ou en cas de panne."""
        if self.llm:
            try:
                return route_by_llm(text, self.kb, self.llm)
            except LLMError as exc:
                self.llm_error = str(exc)
        return route_by_rules(text, self.kb)

    def _new_request(self, text: str) -> list[str]:
        self.llm_error = None
        decision = self.decide(text)
        if decision.intent == "action":
            return self._llm_warning() + self._request_tool(decision.target, text)

        lines: list[str] = []
        if decision.intent == "recherche" and self.llm and self.llm_error is None:
            lines = self._sourced_answer(text)
        if not lines:
            lines = self._show_sources(*self._candidates(text, 3))
        if decision.intent == "diagnostic":
            self.proposed = next(d for d in self.kb.diagnoses if d.id == decision.target)
            lines += ["", f"Un arbre de diagnostic semble correspondre : {self.proposed.title}",
                      "Le lancer ? (oui / non)"]
        return self._llm_warning() + lines

    def _llm_warning(self) -> list[str]:
        return [f"(LLM indisponible : {self.llm_error} ; règles utilisées)"] if self.llm_error else []

    def _sourced_answer(self, text: str) -> list[str]:
        """Réponse rédigée par le LLM avec ses sources ; [] s'il est en panne."""
        replies, articles, filtered = self._candidates(text, LLM_CANDIDATES)
        docs: dict[str, StandardReply | Article] = {_key(r): r for r in replies}
        docs |= {f"article-{a.id}": a for a in articles}
        if not docs:
            return []
        parts = [f"[{i}] {d.title}\n{(d.answer if isinstance(d, StandardReply) else d.content)[:EXCERPT]}"
                 for i, d in docs.items()]
        try:
            result = self.llm.answer(text, "\n\n".join(parts), list(docs))
        except LLMError as exc:
            self.llm_error = str(exc)
            return []
        cited = [docs[i] for i in dict.fromkeys(result.source_ids) if i in docs]
        if not cited:  # une réponse sans source valable n'est jamais affichée
            return ["Aucune source fiable pour cette demande. Résultats les plus proches, à vérifier :"
                    ] + self._show_sources(replies[:3], articles[:3], filtered)
        lines = []
        if isinstance(cited[0], StandardReply):
            # Texte validé par le support : le citer tel quel, une reformulation a inventé une étape.
            lines = [f"Réponse type à copier-coller : {cited[0].title}", "", cited[0].answer, ""]
        elif result.answer:
            lines = ["À faire (synthèse LLM des sources ci-dessous) :", f"  {result.answer}", ""]
        return lines + self._show_sources([d for d in cited if isinstance(d, StandardReply)],
                                          [d for d in cited if isinstance(d, Article)], filtered)

    def _show_sources(self, replies: list[StandardReply], articles: list[Article],
                      filtered: bool) -> list[str]:
        self.last_replies = replies
        lines: list[str] = []
        if replies:
            lines.append("Réponses types (/voir N pour le texte complet) :")
            lines += [f"  {i}. [{_key(r)}] {r.title}" for i, r in enumerate(replies, 1)]
        if articles:
            lines.append("Articles :")
            lines += [f"  - {a.title} ({a.urls[0]})" for a in articles]
        profile = get_profile(self.subscriber_id)
        if profile and filtered:
            lines.append(f"(résultats adaptés à l'offre : {profile.offer})")
        return lines or ["Aucun résultat pour cette demande : reformulez avec d'autres mots."]

    # --- actions hors diagnostic ----------------------------------------------------
    def _clear_action(self) -> None:
        self.action = None
        self.slots = []

    def _free_slots(self) -> list[str]:
        if self.subscriber_id is None:
            return []
        result = self.registry.call("get_appointment_slots", self.subscriber_id)
        return result.data["slots"] if result.ok else []

    def _tool_command(self, arg: str) -> list[str]:
        name, *words = arg.split() or [""]
        if name not in self.registry:
            return [f"Outil inconnu : {name or '?'}. Tapez /outils."]
        if name == "schedule_appointment" and not words:
            return self._request_tool(name, "")
        try:
            return self._run(name, parse_params(self.registry.spec(name).func, words))
        except ValueError as exc:
            return [f"Paramètre invalide : {exc}"]

    def _request_tool(self, tool: str, text: str) -> list[str]:
        """Complète les paramètres d'une action demandée en langage naturel."""
        if tool == "schedule_appointment":
            return self._propose_slots(text)
        params: dict[str, Any] = {}
        if tool == "refresh_config":
            profile = get_profile(self.subscriber_id)
            mobile = profile is not None and profile.reply_tags == ("Mobile",)
            params["target"] = "mobile_profile" if mobile else "freebox"
        elif tool == "open_ticket":
            params = {"category": "support", "priority": "high" if URGENT.search(text) else "normal"}
        return self._run(tool, params)

    def _propose_slots(self, text: str) -> list[str]:
        if self.subscriber_id is None:
            return ["Choisissez d'abord un abonné (/sub ID)."]
        free = self._free_slots()
        if not free:
            return ["Aucun créneau disponible."]
        self.slot_kind = ("remplacement_materiel" if "remplac" in text.lower()
                          else "intervention_technicien")
        found = match_slots(text, free)
        if len(found) == 1:
            return self._run("schedule_appointment", {"kind": self.slot_kind, "slot": found[0]})
        self.slots = found or free
        intro = "Créneaux disponibles :" if found else "Aucun créneau à ce moment. Disponibles :"
        return [intro] + [f"  {i}. {slot_label(s)}" for i, s in enumerate(self.slots, 1)] + [
            "Lequel ? (numéro, ou non pour abandonner)"]

    def _choose_slot(self, text: str) -> list[str]:
        slots = self.slots
        if text.isdigit():
            if not 1 <= int(text) <= len(slots):
                return [f"Choisissez un numéro entre 1 et {len(slots)}, ou non pour abandonner."]
            found = [slots[int(text) - 1]]
        elif parse_answer(text) == "no":
            self.slots = []
            return ["Rendez-vous abandonné."] + self._resume()
        else:
            found = match_slots(text, slots)
            if len(found) != 1:
                return [f"Choisissez un numéro entre 1 et {len(slots)}, ou non pour abandonner."]
        self.slots = []
        return self._run("schedule_appointment", {"kind": self.slot_kind, "slot": found[0]})

    def _run(self, tool: str, params: dict[str, Any]) -> list[str]:
        """Exécute un outil de lecture ; met en attente un outil à effet de bord."""
        if self.subscriber_id is None:
            return ["Choisissez d'abord un abonné (/sub ID)."]
        result = self.registry.call(tool, self.subscriber_id, params)
        if result.needs_confirmation:
            self.action = (tool, params)
            return [f"Action à confirmer : {tool} ({format_data(params)})", "L'exécuter ? (oui / non)"]
        return [f"[{tool}] {format_result(result)}"] + self._resume()

    def _confirm_action(self, text: str) -> list[str]:
        tool, params = self.action
        answer = parse_answer(text)
        if answer is None:
            return [f"Action en attente : {tool} ({format_data(params)})",
                    "Répondez oui pour l'exécuter, non pour l'abandonner."]
        self.action = None
        if answer == "no":
            return [f"Action abandonnée : {tool}"] + self._resume()
        result = self.registry.call(tool, self.subscriber_id, params, confirmed=True)
        if result.ok:
            return [f"Action exécutée : {tool} -> {format_data(result.data)}"] + self._resume()
        return [f"Échec de {tool} : {result.error}"] + self._resume()

    def _resume(self) -> list[str]:
        """Rappelle ce qui était en cours avant une action lancée par /outil."""
        if self.session and (self.session.pending or not self.session.finished):
            return self._after_step()
        return []
