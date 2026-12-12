# ROS Bridge : ce qui manque pour le brancher (contrat D)

**Pour Mohammed, de la part de Hassan.** État relevé le 3 décembre 2026 :
`robotics/` et `contracts/` ne contiennent que des fichiers `.gitkeep` sur toutes
les branches. Le bridge n'est donc pas branché et Flask garde
`NAVIGATION_BACKEND=mock`. Le client HTTP sera écrit une fois les points
ci-dessous fixés : le deviner obligerait à le refaire.

## Ce que le cahier des charges fixe (§7.5)

`POST /internal/navigation/goals`, corps envoyé par Flask, sans autre champ :

```json
{"mission_id": "MIS-0001", "step_id": "STEP-02",
 "target": {"frame": "map", "x": 8.0, "y": 4.0, "yaw": 1.57}}
```

La réponse contient un identifiant de commande et `ACCEPTED`, puis viennent
`RUNNING`, `SUCCEEDED`, `FAILED` ou `CANCELED`.

`step_id` est un simple identifiant. Avec le planificateur de Soufian, les
navigations sont `STEP-01`, `STEP-03` et `STEP-05` ; `STEP-02` et `STEP-04` sont
le chargement et la livraison virtuels, jamais envoyés au bridge.

## À décider ensemble, puis à écrire dans `contracts/`

| # | Question | Ce que Flask suppose aujourd'hui (provisoire) |
|---|---|---|
| 1 | Noms des champs de la réponse ? | `goal_id` et `status` |
| 2 | Suivi : endpoint à consulter (lequel ?) ou notification vers Flask ? | Consultation, environ une fois par seconde |
| 3 | Authentification entre Flask et le bridge ? | Aucune |
| 4 | Même `mission_id` et `step_id` reçus deux fois ? | Même commande renvoyée, un seul déplacement. **Indispensable** : Flask renvoie l'ordre si la réponse se perd |
| 5 | Identifiant de commande unique, même après un redémarrage du bridge ? | Oui, 64 caractères au plus |
| 6 | Réponse pour une commande inconnue, par exemple après un redémarrage ? | Erreur ; l'étape échoue au bout de 10 minutes |
| 7 | Ordre reçu pendant un déplacement, ou refusé par Nav2 ? Codes HTTP ? | Non défini |
| 8 | Délai de navigation côté bridge, et statut renvoyé ? | 10 minutes par étape côté Flask |
| 9 | Comment arrêter le robot après ce délai ? | Impossible : la file est mise en pause |
| 10 | Adresse et port de la VM (`localhost` ne convient pas, §4.3) ? | Non défini |

Le bridge doit répondre au `POST` sans attendre la fin du trajet.

## Ce que Flask garantit déjà, testé avec le mock

- Seul le worker parle au bridge : ni React, ni une requête HTTP d'infirmière.
- Aucun identifiant, rôle ou cookie d'infirmière n'est envoyé.
- L'ordre part d'un plan vérifié, jamais du texte du LLM.
- Un `goal_id` déjà utilisé par une autre étape est refusé, comme une réponse qui
  parle d'une autre commande.
- Un état répété ou en retard est ignoré ; le premier état final gagne.
- Bridge injoignable : nouvel essai à chaque tour, puis échec après 10 minutes.

Le détail des statuts est dans [mission-lifecycle.md](mission-lifecycle.md).
