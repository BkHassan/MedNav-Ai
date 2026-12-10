# Comparaison des LLM pour le parseur (CdC §8.2.1)

Jeu de test : `examples/commandes.json` (16 commandes : 11 complètes, 5 à clarifier).
Une réponse est correcte si la clarification est bien détectée et, pour une commande complète, si l'objet et la destination sont ceux attendus.

Commande : `py intelligence/evaluate.py <fournisseur> [modèle]`

| Configuration | Correctes | Erreurs LLM | Latence moyenne | Coût / confidentialité |
|---|---|---|---|---|
| Gemini — modèle à préciser | non mesuré | non mesuré | non mesuré | API hébergée, clé requise |
| Ollama — modèle à préciser | non mesuré | non mesuré | non mesuré | local, gratuit, données sur la machine |

## Erreurs observées

Non mesuré.

## Choix retenu

À décider après les mesures.
