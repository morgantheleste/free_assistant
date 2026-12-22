"""Mesure la qualité de la recherche : recall@K et MRR sur data/eval/queries.json.

Chaque cas : {"kind": "reply" | "article" | "diagnosis", "query": "...", et au choix
  "expected": [identifiants ou codes RTxxx],
  "expected_title": [morceaux de titre, sans tenir compte des accents ni de la casse],
  "expect_empty": true   (la recherche ne doit RIEN renvoyer : question hors sujet)}
"""

import json
from pathlib import Path

from free_assistant.knowledge.retriever import KnowledgeBase, normalize

K = 3
cases = json.loads(Path("data/eval/queries.json").read_text(encoding="utf-8"))
kb = KnowledgeBase.from_files()


def search(kind: str, query: str) -> list[tuple[str, str]]:
    """Renvoie une liste de (identifiant, titre) pour les K premiers résultats."""
    if kind == "reply":
        return [(r.item.code or r.item.id, r.item.title) for r in kb.search_replies(query, K)]
    if kind == "article":
        return [(r.item.id, r.item.title) for r in kb.search_articles(query, K)]
    return [(r.item.id, r.item.title) for r in kb.select_diagnosis(query, K)]


def is_good(case: dict, ident: str, title: str) -> bool:
    if ident in case.get("expected", []):
        return True
    return any(normalize(part) in normalize(title) for part in case.get("expected_title", []))


hits = 0
reciprocal_ranks = []
for case in cases:
    got = search(case["kind"], case["query"])
    if case.get("expect_empty"):
        ok, rank = not got, 1
    else:
        rank = next((i for i, (ident, title) in enumerate(got, 1) if is_good(case, ident, title)), None)
        ok = rank is not None
    hits += ok
    reciprocal_ranks.append((1 / rank) if (ok and rank) else 0.0)
    shown = [ident for ident, _ in got]
    print(f"{'OK  ' if ok else 'RATE'} [{case['kind']:9}] {case['query']!r}  rang={rank if ok else None}  top{K}={shown}")
    if not ok:
        for ident, title in got:
            print(f"        - {ident}: {title[:70]}")

n = len(cases)
print(f"\nrecall@{K} = {hits}/{n} = {hits / n:.0%}   MRR = {sum(reciprocal_ranks) / n:.2f}")
