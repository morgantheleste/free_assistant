"""Décrit la structure d'un fichier JSON : types, clés, profondeur."""

import json
import sys
from collections import Counter
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "data/flows/diagnoses.json")
data = json.loads(path.read_text(encoding="utf-8"))


def describe(obj, depth=0, max_depth=3, name="racine"):
    pad = "  " * depth
    if isinstance(obj, dict):
        print(f"{pad}{name}: objet ({len(obj)} clés) {list(obj)[:8]}")
        if depth < max_depth:
            for k, v in list(obj.items())[:3]:
                describe(v, depth + 1, max_depth, k)
    elif isinstance(obj, list):
        print(f"{pad}{name}: liste ({len(obj)} éléments)")
        if obj and depth < max_depth:
            describe(obj[0], depth + 1, max_depth, "[0]")
    else:
        print(f"{pad}{name}: {type(obj).__name__} = {str(obj)[:60]!r}")


describe(data)

keys = Counter()


def walk(o):
    if isinstance(o, dict):
        for k, v in o.items():
            keys[k] += 1
            walk(v)
    elif isinstance(o, list):
        for x in o:
            walk(x)


walk(data)
print("\nClés les plus fréquentes :")
for k, n in keys.most_common(25):
    print(f"  {n:5d}  {k}")