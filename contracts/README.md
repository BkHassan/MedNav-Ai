# Contrats entre modules

Règle du CdC (§9.2.2) : tout changement d'API ou de modèle JSON commence ici,
par une proposition approuvée par les modules qui en dépendent. Chaque contrat
a une version, un responsable et un statut.

| Contrat | Dossier | Responsables de validation (CdC §8.6) | Statut |
|---|---|---|---|
| A — React ↔ Flask | [`contract-a/`](contract-a/README.md) | Hassan | 1.1 proposée |
| B — Flask ↔ LLM / planificateur | — | Hassan, Soufian | À publier |
| C — Planificateur ↔ service sémantique | — | Soufian, Yahya | À publier |
| D — Flask ↔ ROS Bridge | — | Hassan, Mohammed | À publier |
| E — États et stocks | — | Yahya, Hassan | À publier |
| `locations.yaml` — zones et poses `map` (§9.5) | — | Nizar, Yahya, Mohammed | À publier |

Tant qu'un contrat n'est pas publié ici, la référence reste le CdC v1.0 (§7).
