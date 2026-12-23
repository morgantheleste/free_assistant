"""Évalue l'orientation des demandes : règles seules, puis LLM local s'il est disponible.

routing.json a servi à régler le prompt ; routing_test.json sert de contrôle : ne pas
modifier le prompt d'après ses erreurs, sinon son score ne prouve plus rien.
"""

import json
import time
from pathlib import Path

from free_assistant.agent import Assistant
from free_assistant.llm.client import default_client

SETS = {"réglage": "data/eval/routing.json", "contrôle": "data/eval/routing_test.json"}

assistant = Assistant.from_files()
client = default_client()
if client:
    print("Chargement du modèle...")
    assistant.llm = client
    assistant.decide("bonjour")  # le temps de chargement ne compte pas dans la mesure

for set_name, path in SETS.items():
    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    for llm in [None] + ([client] if client else []):
        assistant.llm = llm
        label = f"{llm.name if llm else 'règles'} / {set_name}"
        hits = failures = 0
        start = time.perf_counter()
        for case in cases:
            assistant.llm_error = None
            got = assistant.decide(case["query"]).target or "recherche"
            failures += assistant.llm_error is not None
            hits += got == case["expected"]
            if got != case["expected"]:
                print(f"  [{label}] {case['query']!r} : {got} (attendu {case['expected']})")
        seconds = (time.perf_counter() - start) / len(cases)
        print(f"{label} : {hits}/{len(cases)}, {seconds:.1f} s par demande"
              + (f" ({failures} pannes LLM)" if failures else ""))
