# Module intelligence — parseur LLM et Mission Planner

Responsable : Soufian Jalouli (CdC §8.2).

Le module transforme une phrase de l'infirmière en contrat B, puis une réponse sémantique vérifiée (contrat C) en plan de mission. Il ne décide jamais des droits, du stock ni des positions : ces données viennent du module sémantique (Yahya).

```
phrase ──► parser.parse_command ──► contrat B ──► backend ──► semantic ──► contrat C
                                                                              │
          plan (PLANNED / REJECTED) ◄── planner.build_plan ◄─────────────────┘
```

## Fichiers

| Fichier | Rôle |
|---|---|
| `schemas.py` | Contrat B (`ContractB`), réponse du LLM (`ParsedCommand`), contrat C (`SemanticResponse`, `Location`), plan (`PlanResult`, `Step`) |
| `parser.py` | `parse_command(texte, client)` → `ContractB`. Une seule relance si la sortie est mal formée ; `ParserUnavailable` si le LLM ne répond pas |
| `llm_clients.py` | `GeminiClient`, `OllamaClient`, `AnthropicClient` : tous exposent `complete(system, user)` |
| `planner.py` | `build_plan(réponse, base, mission_id)` → plan déterministe en 5 étapes, ou refus avec le code reçu |
| `evaluate.py` | Évaluation par lot sur `examples/commandes.json` (comparaison des LLM, CdC §8.2.1) |
| `examples/` | Commandes de test et réponses sémantiques d'exemple (sources indiquées dans chaque fichier) |
| `tests/` | Tests unitaires, sans réseau ni clé |

## Installation

Depuis la racine du dépôt :

```
py -m venv .venv
.venv\Scripts\python -m pip install -r intelligence/requirements.txt
```

## Configuration du LLM (Gemini)

Dans `.env` à la racine, **jamais dans Git** :

```
GEMINI_API_KEY=<votre clé>
GEMINI_MODEL=<nom du modèle Gemini choisi>
```

La clé part uniquement dans l'en-tête `x-goog-api-key` ; elle n'apparaît ni dans l'URL ni dans les messages d'erreur. Le modèle n'est pas fixé dans le code : il est choisi après la comparaison (voir `RAPPORT_LLM.md`).

En local, sans clé : `OllamaClient("<modèle>")` avec Ollama lancé sur `localhost:11434`.

## Entrées et sorties

Contrat B, seule sortie du parseur (CdC §7.3) :

```json
{"intent": "deliver", "item_query": "kit de pansement",
 "destination_query": "salle 204", "needs_clarification": false}
```

Commande incomplète, hors sujet ou tentative d'injection :

```json
{"intent": "deliver", "item_query": null,
 "destination_query": "salle 204", "needs_clarification": true}
```

Plan produit à partir d'une réponse sémantique autorisée et disponible :

```
STEP-01 NAVIGATE_PICKUP   → pose de retrait (contrat C)
STEP-02 LOAD
STEP-03 NAVIGATE_DROPOFF  → pose de livraison (contrat C)
STEP-04 UNLOAD
STEP-05 NAVIGATE_HOME     → base du robot
```

Refus : `status = "REJECTED"`, aucune étape, et `reason_code` reprend le code du module sémantique (`NOT_AUTHORIZED`, `OUT_OF_STOCK`, `DESTINATION_NOT_FOUND`, `POSE_NOT_FOUND`, `ITEM_NOT_FOUND`…). Sans base du robot, le plan est refusé avec `POSE_NOT_FOUND`.

## Utilisation

```python
from llm_clients import GeminiClient
from parser import parse_command
from planner import build_plan

commande = parse_command("Apporte un kit de pansement à la salle 204", GeminiClient())
# le backend appelle ensuite le module sémantique, puis :
plan = build_plan(reponse_semantique, base_du_robot, "MIS-0001")
```

Dans l'application, c'est le backend (`backend/app/integrations/intelligence.py`) qui charge ces fonctions ; le module ne s'appelle pas lui-même.

## Tests

```
.venv\Scripts\python -m pytest intelligence/tests
```

Évaluation réelle d'un LLM (consomme des appels payants pour Gemini) :

```
.venv\Scripts\python intelligence/evaluate.py gemini
.venv\Scripts\python intelligence/evaluate.py ollama <modèle>
```

## Limites connues

- La pose de la base du robot n'est pas encore fournie (Nizar, Mohammed) : les tests utilisent une base fictive `base_test`.
- La pharmacie n'a pas de pose dans le module sémantique : les médicaments donnent `POSE_NOT_FOUND`.
- La quantité n'est pas dans le contrat B : le backend réserve une unité (CdC §3.1.6).
