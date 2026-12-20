"""Liste les outils et les références de réponses types utilisés par les arbres."""

import json
from collections import defaultdict

from free_assistant.flows.loader import load_diagnoses
from free_assistant.flows.schema import StandardResponseRef, ToolCall

tools = defaultdict(list)
refs = defaultdict(list)
for diag in load_diagnoses():
    for _node, branch, action in diag.iter_actions():
        if isinstance(action, ToolCall):
            tools[action.tool].append((branch.id, action.params))
        elif isinstance(action, StandardResponseRef):
            refs[action.ref].append(branch.id)

print("== Outils ==")
for name, uses in sorted(tools.items()):
    print(f"\n{name}  ({len(uses)} appel(s))")
    for branch_id, params in uses:
        print(f"   {branch_id}: {json.dumps(params, ensure_ascii=False)}")

print("\n== Réponses types référencées ==")
for ref, branches in sorted(refs.items()):
    print(f"  {ref}  <- {', '.join(branches)}")
