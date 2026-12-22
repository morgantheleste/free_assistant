"""Chargement et nettoyage de la base de connaissances SQLite."""

from __future__ import annotations

import re
import sqlite3
import unicodedata
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

DEFAULT_DB = Path("data/prod_knowledge.sqlite3")


@dataclass(frozen=True)
class Article:
    """Article d'assistance (site assistance.free.fr), dédoublonné."""

    id: str
    title: str
    content: str
    tags: tuple[str, ...]
    urls: tuple[str, ...]


@dataclass(frozen=True)
class StandardReply:
    """Réponse type (RT) à copier-coller pour l'abonné."""

    id: str
    code: str | None  # ex. "RT101", None si absent du libellé
    title: str
    answer: str
    tags: tuple[str, ...]


def clean_text(text: str | None) -> str:
    """Normalise le texte : unicode, apostrophes, espaces."""
    if not text:
        return ""
    text = unicodedata.normalize("NFKC", text)  # espaces insécables, etc.
    text = text.replace("\u2019", "'")  # apostrophe typographique
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)  # espaces autour des sauts de ligne
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

def parse_tags(raw: str | None) -> tuple[str, ...]:
    """Transforme 'a, b, c' en ('a', 'b', 'c'), sans vides ni doublons."""
    if not raw:
        return ()
    seen: dict[str, None] = {}
    for tag in raw.split(","):
        tag = tag.strip()
        if tag:
            seen.setdefault(tag)
    return tuple(seen)


def parse_rt_title(question: str | None) -> tuple[str | None, str]:
    """Extrait (code, titre) d'un libellé de réponse type.

    'RT101 - Désactiver le Wi-Fi...' (précédé d'un emoji) -> ('RT101', 'Désactiver le Wi-Fi...')
    '[Mobile] Régler une facture'    -> (None, 'Régler une facture (Mobile)')
    """
    question = clean_text(question)
    match = re.match(r"^\W*(RT\d+)\s*[-–—:]?\s*(.+)$", question)
    if match:
        return match.group(1), match.group(2).strip()
    tagged = re.match(r"^\W*?\[([^\]]+)\]\s*(.+)$", question)
    if tagged:
        return None, f"{tagged.group(2).strip()} ({tagged.group(1).strip()})"
    title = re.sub(r"^\W+", "", question)
    title = re.sub(r"^RT\s*[-–—:]?\s+", "", title)
    return None, title


def load_articles(db_path: Path = DEFAULT_DB) -> list[Article]:
    """Charge la table `assistance` : nettoyage, retrait des vides, dédoublonnage."""
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute(
            "SELECT url, title, tags, content_without_url FROM assistance"
        ).fetchall()

    merged: dict[str, dict] = {}  # clé = contenu normalisé
    for url, title, tags, content in rows:
        content = clean_text(content)
        if not content:
            continue
        entry = merged.setdefault(
            content.casefold(),
            {"title": clean_text(title), "content": content, "tags": {}, "urls": {}},
        )
        for tag in parse_tags(tags):
            entry["tags"].setdefault(tag)
        entry["urls"].setdefault(url)

    articles = []
    for entry in merged.values():
        urls = tuple(entry["urls"])
        articles.append(
            Article(
                id=urls[0].rstrip("/").rsplit("/", 1)[-1],
                title=entry["title"],
                content=entry["content"],
                tags=tuple(entry["tags"]),
                urls=urls,
            )
        )
    return articles


def load_standard_replies(db_path: Path = DEFAULT_DB) -> list[StandardReply]:
    """Charge la table `rt` (réponses types)."""
    with closing(sqlite3.connect(db_path)) as conn:
        rows = conn.execute("SELECT id, question, answer, tags FROM rt").fetchall()

    replies = []
    for rid, question, answer, tags in rows:
        answer = clean_text(answer)
        if not answer:
            continue
        code, title = parse_rt_title(question)
        replies.append(
            StandardReply(id=rid, code=code, title=title, answer=answer, tags=parse_tags(tags))
        )
    return replies