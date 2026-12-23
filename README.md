# Free Assistant

Assistant en ligne de commande pour les conseillers du support Free. Le conseiller écrit en
langage naturel ; l'assistant retrouve les réponses types et les articles utiles, propose un
**diagnostic guidé** quand un arbre correspond, exécute des **actions simulées** (état de ligne,
ticket…) avec confirmation, et renvoie des réponses structurées utilisables pendant l'appel.

Un **LLM local** (via [Ollama](https://ollama.com)) interprète la demande et choisit les sources : réponse type affichée telle quelle, article résumé.
Aucune clé API, aucune donnée envoyée à l'extérieur. Il est facultatif : si Ollama est absent ou en
panne, l'assistant continue avec des règles et la recherche BM25.

## Installation

Prérequis : [uv](https://docs.astral.sh/uv/) (il installe Python 3.12 si besoin).

```bash
uv sync
```

Pour activer le LLM (facultatif) :

```bash
ollama pull qwen2.5:3b      # une seule fois ; l'application Ollama doit être lancée
```

Le modèle est détecté au démarrage. Pour en changer : `export FREE_ASSISTANT_MODEL="gemma3:4b"`.
La première demande est plus lente, le temps de charger le modèle.

## Données

Deux fichiers fournis avec le test ne sont **pas versionnés** (contenu Free). Placez-les ainsi :

| Fichier | Emplacement |
|---|---|
| Base SQLite (tables `assistance` et `rt`) | `data/prod_knowledge.sqlite3` |
| Arbres de diagnostic | `data/flows/diagnoses.json` |

Sont versionnés : `data/flows/sr_mapping.json` (table de correspondance, identifiants seulement)
et `data/eval/queries.json` (requêtes d'évaluation inventées).

Les chemins sont relatifs : lancez les commandes **depuis la racine du projet**.

## Utilisation

```bash
uv run assistant --sub S-FIX-001
```

Écrivez la demande de l'abonné telle quelle (`la box n'a plus internet depuis ce matin`).
L'assistant affiche les réponses types et articles les plus proches ; si un arbre correspond, il
propose de le lancer (`oui` / `non`). Pendant un diagnostic, répondez par `oui` ou `non`.

| Commande | Effet |
|---|---|
| `/sub [ID]` | Choisir l'abonné (sans ID : liste) |
| `/flows`, `/diag ID` | Lister / lancer un arbre |
| `/voir N` | Texte complet de la réponse type n° N (à copier-coller) |
| `/outils` | Lister les outils |
| `/outil NOM [param=valeur]` | Lancer un outil (ex. `/outil speedtest_history days=3`) |
| `/back`, `/reset` | Question précédente / abandon du diagnostic |
| `/help`, `/quit` | Aide / quitter |

Les actions se demandent aussi en langage naturel : `prends un RDV technicien mardi matin`,
`rafraîchis la config de la box`, `ping la box`, `ouvre un ticket`.

Les actions à effet de bord (`open_ticket`…) ne s'exécutent **qu'après confirmation** du conseiller.

Abonnés fictifs : `S-FIX-001` (ligne cuivre instable), `S-FIX-002` (fibre stable, Wi-Fi dégradé),
`S-MOB-001` (cellule saturée, VoWiFi désactivé), `S-BIL-001` (prélèvement rejeté).

### Exemple

```text
conseiller> la box n'a plus internet depuis ce matin
  Un arbre de diagnostic semble correspondre : Ligne fixe / Freebox: baisse de débit ...
  Le lancer ? (oui / non)
conseiller> oui
  Mesures :
    [line_metrics] window_minutes=120, metrics=sync_events=4, ...
    [speedtest_history] débit descendant de 6.3 à 17.8 Mbit/s sur 7 tests (dernier : 6.3)
  Les indicateurs de synchro montrent-ils une instabilité ... ? (oui / non)
conseiller> non
  ATTENTION : 4 désynchronisations mesurées : la ligne paraît instable. Vérifiez, ou /back pour corriger.
  Consigne : Si la ligne est stable, investiguer la saturation LAN/Wi-Fi, QoS, ...
```

## Tests et outils

```bash
uv run pytest                      # tests unitaires et d'intégration
uv run python scripts/eval_retrieval.py     # recall@3 et MRR de la recherche
uv run python scripts/eval_routing.py       # choix de l'arbre ou de l'outil : règles, puis LLM
uv run python scripts/try_search.py "voyant rouge" --tags "Freebox Pop"
uv run python scripts/demo_flow.py diag_fixed_001 S-FIX-001   # parcourir un arbre
uv run python scripts/show_reply.py RT74    # afficher une réponse type en entier
```

Les tests qui lisent les données Free sont ignorés automatiquement si les fichiers sont absents.

## Architecture

```text
Conseiller (texte libre)
   |
   v
cli.py ---> agent.py (décision LLM ou règles) -> knowledge/retriever.py   BM25 : articles, réponses types, arbres
                       |                  ---> flows/engine.py          FlowSession : avance dans un arbre
                       |                  ---> tools/registry.py        outils simulés, confirmation obligatoire
                       '--------------------> flows/references.py       SR_* (arbres) -> réponses types (base)
```

| Module | Rôle |
|---|---|
| `knowledge/loader.py` | Lit la SQLite, nettoie les textes, dédoublonne les articles |
| `knowledge/retriever.py` | Recherche BM25 (tokenisation française, filtre par tags, copies regroupées) |
| `flows/schema.py` | Modèles Pydantic des arbres ; validation (références, cycles, atteignabilité) |
| `flows/engine.py` | Moteur déterministe : branche, outils, réponses types, retour arrière |
| `flows/references.py` | Table `SR_*` vers réponses types, avec contrôles |
| `tools/` | 17 outils simulés (13 des arbres + 4 extensions), abonnés fictifs, profils |
| `llm/client.py` | Interface LLM, client Ollama |
| `routing.py` | Oriente la demande : arbre, action ou recherche (LLM ou règles) |
| `actions.py` | Actions en langage naturel : règles, créneaux, affichage des résultats |
| `flows/checks.py` | Avertit quand la réponse du conseiller contredit les mesures |
| `agent.py`, `cli.py` | Orchestration et interface |

## Hypothèses et limites

- **Nœud de départ** d'un arbre : le premier de la liste (le fichier ne l'indique pas).
- **Outils** : les relevés (lecture seule) des deux branches sont affichés avec la question, car ils
  servent à y répondre ; les actions à effet de bord attendent le choix de la branche.
- **Références `SR_*`** : aucun document ne les relie aux réponses types ; la table est une
  correspondance établie à la main (`data/flows/sr_mapping.json`).
- **4 outils sont des extensions** citées par l'énoncé mais absentes des arbres :
  `ping_freebox`, `refresh_config`, `get_appointment_slots`, `schedule_appointment`.
- La recherche est **lexicale** (BM25) : elle gère mal les paraphrases ; un lexique de domaine
  (`DOMAIN_KEYWORDS`) compense pour la sélection d'arbre.
- **LLM** : un petit modèle local se trompe plus souvent qu'un grand ; d'où les garde-fous (sources
  vérifiées, confirmations, repli). L'interface `LLMClient` permet d'en brancher un autre.
- Le contrôle de contradiction ne couvre que la question de stabilité de la ligne fixe.
- Données d'abonnés **fictives** ; aucune donnée personnelle réelle.