"""Essaie une requête sur toute la base : uv run python scripts/try_search.py "ma requête" """

import sys

from free_assistant.knowledge.retriever import KnowledgeBase

query = " ".join(sys.argv[1:]) or "box rouge pas d'internet"
kb = KnowledgeBase.from_files()

print(f"Requête : {query!r}")
print("\n== Arbres de diagnostic ==")
for r in kb.select_diagnosis(query, k=3):
    print(f"  {r.score:6.2f}  {r.item.id}  {r.item.title}")

print("\n== Réponses types ==")
for r in kb.search_replies(query, k=3):
    print(f"  {r.score:6.2f}  [{r.item.code or r.item.id}] {r.item.title}")

print("\n== Articles ==")
for r in kb.search_articles(query, k=5):
    print(f"  {r.score:6.2f}  {r.item.title}  ({r.item.urls[0]})")
