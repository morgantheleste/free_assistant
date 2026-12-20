"""Pour chaque référence SR_* des arbres, propose les réponses types les plus proches.

Le résultat sert à construire à la main la table SR_* -> réponse type (à valider).
"""

from free_assistant.flows.schema import AdvisorNote, StandardResponseRef
from free_assistant.knowledge.retriever import KnowledgeBase

kb = KnowledgeBase.from_files()

for diag in kb.diagnoses:
    for node in diag.nodes:
        for branch in node.branches:
            refs = [a for a in branch.actions if isinstance(a, StandardResponseRef)]
            if not refs:
                continue
            notes = " ".join(a.text for a in branch.actions if isinstance(a, AdvisorNote))
            query = f"{node.label} {notes}"
            for ref in refs:
                print(f"\n{ref.ref}  (branche {branch.id})")
                print(f"  contexte : {query[:110]}...")
                for r in kb.search_replies(query, k=3):
                    print(f"    {r.score:6.2f}  [{r.item.code or r.item.id}] {r.item.title}")
