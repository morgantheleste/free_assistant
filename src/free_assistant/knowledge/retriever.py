"""Recherche lexicale (BM25) sur les articles, les réponses types et les arbres de diagnostic."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Generic, TypeVar

from rank_bm25 import BM25Okapi

from free_assistant.flows.loader import DEFAULT_DIAGNOSES, load_diagnoses
from free_assistant.flows.schema import Diagnosis
from free_assistant.knowledge.loader import (
    DEFAULT_DB,
    Article,
    StandardReply,
    load_articles,
    load_standard_replies,
)

T = TypeVar("T")

# Mots vides courants, écrits sans accents : le texte est normalisé avant le filtrage.
STOPWORDS = frozenset(
    "au aux avec ce ces cet cette dans de des du elle elles en et il ils je la le les "
    "leur leurs ma mais me mes mon ne nos notre nous on ou par pour qui que quoi sa se "
    "ses si son sur ta te tes ton tu un une vos votre vous est sont etre ete ai as avons "
    "avez ont comme donc car ni aussi cela ca".split()
)

TITLE_WEIGHT = 3  # le titre est répété pour peser plus que le corps du texte

_TOKEN = re.compile(r"[^\W_]+")  # lettres et chiffres (le tiret bas sépare les mots)
_WIFI = re.compile(r"wi[\s\-]?fi")


def normalize(text: str) -> str:
    """Minuscules (casefold) et suppression des accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _stem(token: str) -> str:
    """Racinisation minimale : pluriels en s, aux et eux (coupures, reseaux, lieux)."""
    if len(token) > 4 and token.endswith(("s", "aux", "eux")):
        return token[:-1]
    return token


def tokenize(text: str) -> list[str]:
    """Découpe un texte français en mots normalisés, sans mots vides."""
    text = _WIFI.sub("wifi", normalize(text))
    tokens = []
    for token in _TOKEN.findall(text):
        if token in STOPWORDS or (len(token) < 2 and not token.isdigit()):
            continue
        tokens.append(_stem(token))
    return tokens


@dataclass(frozen=True)
class SearchResult(Generic[T]):
    """Un document trouvé et son score BM25 (plus il est haut, plus il est pertinent)."""

    item: T
    score: float


class BM25Index(Generic[T]):
    """Index BM25 sur une liste d'objets, chacun associé à un texte."""

    def __init__(self, items: Sequence[T], texts: Sequence[str]) -> None:
        if len(items) != len(texts):
            raise ValueError("items et texts doivent avoir la même longueur")
        self._items = list(items)
        corpus = [tokenize(text) for text in texts]
        self._bm25 = BM25Okapi(corpus) if any(corpus) else None

    def __len__(self) -> int:
        return len(self._items)

    def search(
        self,
        query: str,
        k: int = 3,
        *,
        predicate: Callable[[T], bool] | None = None,
        min_score: float = 0.0,
    ) -> list[SearchResult[T]]:
        """Renvoie les k meilleurs documents (score > min_score), du plus au moins pertinent."""
        terms = tokenize(query)
        if not terms or self._bm25 is None or k < 1:
            return []
        scores = self._bm25.get_scores(terms)
        ranked = sorted(range(len(self._items)), key=lambda i: scores[i], reverse=True)
        results: list[SearchResult[T]] = []
        for i in ranked:
            if scores[i] <= min_score:
                break  # trié par score décroissant : tout le reste est moins bon
            if predicate is not None and not predicate(self._items[i]):
                continue
            results.append(SearchResult(self._items[i], float(scores[i])))
            if len(results) == k:
                break
        return results


def _weighted(title: str, *others: str) -> str:
    return " ".join([title] * TITLE_WEIGHT + list(others))


def article_text(article: Article) -> str:
    return _weighted(article.title, " ".join(article.tags), article.content)


def reply_text(reply: StandardReply) -> str:
    return _weighted(reply.title, reply.code or "", " ".join(reply.tags), reply.answer)


# Vocabulaire des conseillers par domaine. Les arbres ne contiennent que quelques mots
# (titre et symptômes) : sans ce lexique, « ma box n'a plus internet » ne trouverait rien.
# Palliatif volontaire et documenté ; les embeddings ou le LLM le remplaceront à terme.
DOMAIN_KEYWORDS: dict[str, str] = {
    "ligne_fixe": (
        "freebox box internet connexion wifi debit lent lenteur coupure deconnexion "
        "ligne fibre adsl routeur reseau synchronisation"
    ),
    "mobile": (
        "mobile forfait telephone portable smartphone appel appels data 4g 5g reseau "
        "couverture sim sms"
    ),
    "facturation_et_compte": (
        "facture factures paiement payer prelevement impaye rejet compte abonne espace "
        "suspension iban"
    ),
}


def diagnosis_text(diag: Diagnosis) -> str:
    return _weighted(
        diag.title,
        diag.domain,
        DOMAIN_KEYWORDS.get(diag.domain, ""),
        " ".join(diag.entrypoint.signals),
        diag.entrypoint.summary,
    )


def _tag_filter(tags: Iterable[str] | None) -> Callable[..., bool] | None:
    """Prédicat qui garde les documents portant au moins un des tags demandés."""
    if not tags:
        return None
    wanted = {tag.casefold() for tag in tags}
    return lambda item: any(tag.casefold() in wanted for tag in item.tags)


class KnowledgeBase:
    """Trois index : articles, réponses types et arbres de diagnostic."""

    def __init__(
        self,
        articles: Sequence[Article],
        replies: Sequence[StandardReply],
        diagnoses: Sequence[Diagnosis],
    ) -> None:
        self.articles = tuple(articles)
        self.replies = tuple(replies)
        self.diagnoses = tuple(diagnoses)
        self._articles = BM25Index(self.articles, [article_text(a) for a in self.articles])
        self._replies = BM25Index(self.replies, [reply_text(r) for r in self.replies])
        self._diagnoses = BM25Index(self.diagnoses, [diagnosis_text(d) for d in self.diagnoses])

    @classmethod
    def from_files(
        cls, db_path: Path = DEFAULT_DB, diagnoses_path: Path = DEFAULT_DIAGNOSES
    ) -> KnowledgeBase:
        return cls(
            load_articles(db_path), load_standard_replies(db_path), load_diagnoses(diagnoses_path)
        )

    def search_articles(
        self, query: str, k: int = 3, tags: Iterable[str] | None = None
    ) -> list[SearchResult[Article]]:
        return self._articles.search(query, k, predicate=_tag_filter(tags))

    def search_replies(
        self, query: str, k: int = 3, tags: Iterable[str] | None = None
    ) -> list[SearchResult[StandardReply]]:
        """Meilleures réponses types. Les copies d'un même texte ne sont montrées qu'une fois."""
        candidates = self._replies.search(query, k * 4, predicate=_tag_filter(tags))
        unique: list[SearchResult[StandardReply]] = []
        position: dict[str, int] = {}
        for result in candidates:
            key = " ".join(normalize(result.item.answer).split())
            if key in position:
                kept = unique[position[key]]
                if kept.item.code is None and result.item.code is not None:
                    # même texte : on préfère la copie qui porte un code RTxxx
                    unique[position[key]] = SearchResult(result.item, kept.score)
                continue
            position[key] = len(unique)
            unique.append(result)
        return unique[:k]
    
    def select_diagnosis(self, query: str, k: int = 1) -> list[SearchResult[Diagnosis]]:
        """Choisit le ou les arbres de diagnostic les plus proches du problème décrit."""
        return self._diagnoses.search(query, k)
