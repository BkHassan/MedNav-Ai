# MedNav AI : application Web des infirmières

Portail React + Vite, utilisable sur téléphone et sur ordinateur (CdC §8.1).
Il ne parle qu'à Flask, selon le [contrat A](../contracts/contract-a/README.md).

| Page | Adresse | Rôle (CdC §8.1) |
|---|---|---|
| Connexion | `/connexion` | Point 1 : connexion, session conservée, rôle affiché |
| Tableau de bord | `/` | Point 2 : zone de texte, envoi ; tableau des demandes du jour de toutes les infirmières (n°, infirmière, demande, heure, statut), la plus récente en haut, mis à jour toutes les 5 secondes ; jours précédents au choix |
| Suivi d'une mission | `/missions/MIS-0001` | Point 2 : progression des étapes, notification de succès, de refus ou d'échec, journal |
| Historique commun | `/historique` | Point 3 : auteur, article, destination, statut, date, recherche et filtres |

## Installation

Node.js 24 et npm 11, depuis `frontend/` :

```powershell
npm ci
```

`npm ci` installe exactement les versions de `package-lock.json` (CdC §9.2.5).

## Démarrage

Lancer d'abord Flask et le worker (voir [backend/README.md](../backend/README.md)), puis :

```powershell
npm run dev
```

Ouvrir `http://localhost:5173`. Vite transmet les appels `/api` à Flask
(`http://localhost:5000`, ou la valeur de la variable `API_TARGET`) : la page et
l'API ont la même origine, donc le cookie de session est envoyé sans réglage CORS.

Comptes fictifs : `amina.standard`, `lina.standard` (STANDARD), `sara.majeure`,
`nora.majeure` (MAJEURE) ; mot de passe de développement `MedNav-dev-2026`.

### Démonstration sur téléphone

Le téléphone et l'ordinateur doivent être sur le même réseau Wi-Fi.

1. Trouver l'adresse IP de l'ordinateur : `ipconfig` (par exemple `192.168.1.20`).
2. Dans `.env`, mettre `FRONTEND_ORIGIN=http://192.168.1.20:5173`, puis
   redémarrer Flask. Sinon, Flask refuse les envois venant du téléphone (403 :
   protection contre les requêtes d'un autre site).
3. Lancer `npm run dev -- --host`, puis ouvrir `http://192.168.1.20:5173` sur le
   téléphone. Autoriser Node.js dans le pare-feu Windows si Windows le demande.

Remettre `FRONTEND_ORIGIN=http://localhost:5173` après la démonstration.

## Vérifications

```powershell
npm test        # tests de tests/frontend (Vitest + Testing Library)
npm run lint    # ESLint
npm run build   # version de production dans dist/
```

Les tests sont dans `tests/frontend/` (CdC §9.1). Ils simulent Flask avec des
réponses du contrat A et vérifient notamment :

- la session : retour à la connexion sur une session expirée (T-09) ;
- une seule mission par commande, même renvoyée après une coupure réseau ;
- le suivi jusqu'à l'état final, puis l'arrêt des interrogations (F-05) ;
- un refus motivé sans déplacement (T-02) et un retour impossible présenté comme
  un incident, jamais comme une réussite (T-10) ;
- le tableau du jour : nouvelle demande en haut, jours précédents, mise à jour
  automatique seulement pour aujourd'hui ;
- les filtres de l'historique, conservés dans l'adresse ;
- un libellé français pour chaque code du contrat A.

## Choix techniques

- **Sécurité** : React ne lit jamais le jeton de session (cookie HttpOnly). Les
  droits sont vérifiés par Flask ; React n'en déduit rien (CdC §2.4).
- **Suivi** : React relit `GET /api/missions/:id` toutes les 2 secondes jusqu'à
  `is_final`. Le CdC exclut les notifications push en V1 (§2.1).
- **Codes inconnus** : un statut ou un `reason_code` absent de `src/labels.js`
  s'affiche tel quel, sans être masqué. La liste commune des codes est provisoire.
- **Dates** : reçues en UTC, affichées à l'heure du téléphone. Le tableau du
  jour demande à Flask les missions entre deux minuits locaux : à minuit, il
  repart de zéro, sans rien effacer dans MySQL.
- **Statut simple** dans le tableau du jour : Validée, Refusée, Échec ou En
  cours. Le statut exact du CdC (§6.3) reste sur la page de la mission.

## Captures

Prises avec les mocks (aucun robot réel), sur un écran de téléphone de 390 px,
puis sur un ordinateur : [`docs/captures/`](docs/captures).

| Capture | Contenu |
|---|---|
| `01-connexion.png` | Connexion |
| `02-nouvelle-demande.png` | Tableau de bord : saisie d'une commande et tableau des demandes du jour (sur MySQL) |
| `03-suivi-en-cours.png` | Mission en cours d'analyse |
| `04-suivi-termine.png` | Livraison terminée, étapes et retour à la base |
| `05-refus-motive.png` | Médicament refusé à une infirmière standard (T-02) |
| `06-historique-mobile.png` | Historique commun sur téléphone |
| `07-historique-ordinateur.png` | Historique commun sur ordinateur, vu par une autre infirmière (F-04) |
