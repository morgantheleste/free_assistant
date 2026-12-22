# Free Assistant

Assistant CLI en langage naturel pour conseillers support : recherche dans la base
de connaissances, diagnostics guidés et actions simulées.

## Installation
    uv sync

## Données
Placer les bases fournies dans `data/prod_knowledge.sqlite3` et `data/flows/diagnoses.json` (non versionnées).

## Lancement
    uv run assistant

## Tests
    uv run pytest