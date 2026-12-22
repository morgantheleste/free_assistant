"""Essaie une requête sur toute la base.

Exemples :
    uv run python scripts/try_search.py "la box clignote en rouge"
    uv run python scripts/try_search.py "voyant rouge" --tags "Freebox Pop"
"""

import argparse

from free_assistant.knowledge.retriever import KnowledgeBase

parser = argparse.ArgumentParser(description="Essaie une requête sur la base de connaissances.")
parser.add_argument("query", nargs="*", help="la phrase du conseiller")
parser.add_argument("--tags", nargs="+", help="ne garder que les documents portant l'un de ces tags")
args = parser.parse_args()

query = " ".join(args.query) or "box rouge pas d'internet"
kb = KnowledgeBase.from_files()

print(f"Requête : {query!r}" + (f"   (tags : {args.tags})" if args.tags else ""))
print("\n== Arbres de diagnostic ==")
for r in kb.select_diagnosis(query, k=3):
    print(f"  {r.score:6.2f}  {r.item.id}  {r.item.title}")

print("\n== Réponses types ==")
for r in kb.search_replies(query, k=3, tags=args.tags):
    print(f"  {r.score:6.2f}  [{r.item.code or r.item.id}] {r.item.title}")

print("\n== Articles ==")
for r in kb.search_articles(query, k=5, tags=args.tags):
    print(f"  {r.score:6.2f}  {r.item.title}  ({r.item.urls[0]})")
