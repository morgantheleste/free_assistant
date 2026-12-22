"""Affiche des réponses types en entier : uv run python scripts/show_reply.py RT74 RT312"""

import sys

from free_assistant.knowledge.loader import load_standard_replies

wanted = set(sys.argv[1:])
for reply in load_standard_replies():
    if (reply.code or reply.id) in wanted:
        print("=" * 70)
        print(f"[{reply.code or reply.id}] {reply.title}")
        print("tags :", ", ".join(reply.tags))
        print("-" * 70)
        print(reply.answer)
