"""Détail des arbres de diagnostic : nœuds, types, outils, conditions."""

import json
from collections import Counter
from pathlib import Path

data = json.loads(Path("data/flows/diagnoses.json").read_text(encoding="utf-8"))
diags = data["diagnoses"]

# --- vue d'ensemble de chaque arbre ---
for d in diags:
    print("=" * 70)
    print(d["id"], "|", d["domain"], "|", d["title"])
    print("entrypoint :", d["entrypoint"])
    print("clés de l'arbre :", list(d))
    nodes = d["nodes"]
    items = nodes.items() if isinstance(nodes, dict) else enumerate(nodes)
    print(f"nodes : {type(nodes).__name__} de {len(nodes)} éléments")
    for key, n in items:
        nxt = n.get("next") if isinstance(n, dict) else None
        print(f"  - {n.get('id', key)} | type={n.get('type')} | clés={list(n)} | next={nxt}")

# --- récapitulatif global ---
types, tools, conditions = Counter(), Counter(), []


def walk(o):
    if isinstance(o, dict):
        if "type" in o:
            types[str(o["type"])] += 1
        if "tool" in o:
            tools[str(o["tool"])] += 1
        if "condition" in o and len(conditions) < 12:
            conditions.append(o["condition"])
        for v in o.values():
            walk(v)
    elif isinstance(o, list):
        for x in o:
            walk(x)


walk(diags)
print("\n=== Types de nœuds ===", dict(types))
print("=== Outils appelés ===", dict(tools))
print("=== Exemples de conditions ===")
for c in conditions:
    print("  ", c)

# --- un exemple complet par type de nœud ---
print("\n=== Un exemple complet par type ===")
seen = set()


def examples(o):
    if isinstance(o, dict):
        t = o.get("type")
        if t is not None and "id" in o and t not in seen:
            seen.add(t)
            print(f"\n-- type {t!r} --")
            print(json.dumps(o, ensure_ascii=False, indent=2)[:1200])
        for v in o.values():
            examples(v)
    elif isinstance(o, list):
        for x in o:
            examples(x)


examples(diags)

print("\n=== Outcomes du premier arbre ===")
print(json.dumps(diags[0]["outcomes"], ensure_ascii=False, indent=2)[:2000])