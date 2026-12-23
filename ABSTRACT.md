# Abstract : assistant CLI pour le support Free

## Problème

Un conseiller doit aider un abonné en temps réel avec trois sources : une base d'assistance
(1301 articles, 483 réponses types à copier-coller), des arbres de diagnostic (JSON) et des
systèmes internes (état de ligne, tickets). Il faut une interface en langage naturel qui
retrouve la bonne information, guide un diagnostic et déclenche des actions, avec des réponses
structurées et fiables.

## Solution

Le principe directeur : **un modèle probabiliste ne doit jamais décider seul d'une action ni du
cheminement d'un diagnostic**. Le code est déterministe et testable ; le langage libre n'est
qu'une entrée à interpréter.

- **Données** : nettoyage Unicode, dédoublonnage des articles (130 doublons fusionnés), titres
  des réponses types normalisés. Un article est un document (médiane de 747 caractères) : pas de
  découpage en morceaux.
- **Recherche** : BM25 maison autour de `rank_bm25` (minuscules, accents, mots vides, pluriels,
  « Wi-Fi » unifié, titre pondéré), trois index (articles, réponses types, arbres), filtre par
  tags selon l'offre de l'abonné avec repli sans filtre.
- **Diagnostic** : les arbres sont validés par Pydantic au chargement (références, cycles,
  atteignabilité). `FlowSession` fait avancer le conseiller, exécute les outils de la branche
  choisie, résout les réponses types et permet le retour arrière.
- **Outils** : 17 outils simulés derrière un registre qui valide les paramètres par signature
  et **impose une confirmation** pour toute action à effet de bord.
- **LLM local (Ollama)** : un premier appel choisit un code dans une liste fermée (arbre, action
  ou recherche) ; pour une recherche, un second sélectionne les sources parmi 8 candidats BM25.
  Une réponse type est affichée mot pour mot ; seul un article est résumé. Le schéma JSON interdit les codes inconnus et le code masque toute
  réponse sans source valable.
- **Agent** : les ordres explicites (« ping la box ») passent par des règles, le reste par le LLM ;
  sans LLM, tout passe par les règles. Une proposition d'arbre passe
  toujours par une confirmation du conseiller, ce qui neutralise les faux positifs.

## Choix techniques et business

| Choix | Raison |
|---|---|
| LLM local et facultatif (Ollama), pas d'API payante | Données d'abonnés jamais envoyées à un tiers ; exécutable par tout évaluateur, démo fiable, tests gratuits |
| Moteur de diagnostic déterministe | Reproductible, testable, auditable ; le LLM propose un arbre mais n'y avance pas |
| Confirmation dans le registre, pas dans l'agent | La sécurité ne dépend pas du modèle |
| Table `SR_*` validée à la main | Les arbres citent des réponses par un nom symbolique ; le classement automatique se trompait parfois (ex. un Freeplug proposé pour un réglage mobile) |
| Dégradation gracieuse | Une référence sans équivalent affiche seulement la consigne du conseiller |

## Évaluation

Jeu de 19 requêtes (`data/eval/queries.json`) : **recall@3 = 18/19 (95 %), MRR = 0,92**.
Les 9 réponses types, 4 articles et 5 sélections d'arbre sur 6 sont corrects ; l'échec est
documenté : « voyant rouge freebox pop » sélectionne un arbre « débit » alors qu'aucun arbre ne
traite des voyants. Un cas proche (« facturé par Free » ou par Disney+) tombe au rang 2.
**Réserve** : ce jeu a été écrit à partir de thèmes déjà observés, le score est optimiste.

**Orientation des demandes** (arbre, action ou recherche), sur deux jeux de 15 phrases :

| Méthode | Réglage | Contrôle | Temps par demande |
|---|---|---|---|
| Règles et BM25 | 10/15 | 4/15 | < 0,1 s |
| `gemma3:4b` | 15/15 | 11/15 | 0,8 s |
| `qwen2.5:3b` (retenu) | 15/15 | 15/15 | 0,3 s |

Un premier essai demandait au modèle d'orienter et de rédiger en un seul appel : 7/15 et 5,3 s
(`gemma3:4b`, jeu de réglage). Deux appels courts et une liste de choix fermée ont corrigé cela.
**Réserve** : 15 phrases de contrôle, non écrites par des conseillers, et qui ont aussi servi à
choisir le modèle. La qualité des résumés n'est pas encore mesurée ; en essai
manuel, le modèle a ajouté une étape absente d'une réponse type, d'où leur affichage mot pour mot.

Enseignements de l'analyse des résultats : les scores BM25 ne sont pas comparables d'une
requête à l'autre (pas de seuil absolu de pertinence) ; un mot présent dans la moitié des
documents a un poids nul (piège sur de petits corpus, rencontré dans les tests) ; la recherche
lexicale échoue sur les paraphrases (d'où le lexique de domaine, un palliatif assumé).

## Limites et suite

1. **Embeddings écartés pour l'instant** : une recherche hybride (BM25 + embeddings, fusion RRF) a été
   testée et donne 14/19 contre 18/19 pour BM25 seul. À réévaluer sur un jeu plus large.
2. **Réponses oui/non** : elles restent interprétées par règles, pas par le LLM.
3. **Contradictions** : le contrôle réponse / mesures ne couvre que la stabilité de la ligne fixe ;
   l'étendre aux autres `expected_evidence` des arbres.
4. **Jeu d'évaluation** à étendre (20 à 30 cas dont des cas difficiles, requêtes rédigées par un tiers).
5. **Production** : index persistant, vrais clients d'API à la place du backend simulé,
   journal d'audit, gestion des données personnelles.

## Hypothèses à valider avec Free

- Le nœud de départ d'un arbre est-il le premier de la liste ?
- Les outils d'une branche servent-ils bien à répondre à la question (choix retenu) ?
- Les références `SR_*` correspondent-elles à des réponses types précises de la base ?
