# Avis frauduleux : règles de travail

Après chaque compactage ou reprise : relire `PROMPT.md`, puis `ETAT.md`. `PROMPT.md` l'emporte sur le cahier des charges.

## Vérité
- Tout chiffre publié vient de `resultats/*.json` ou de la base. Jamais de chiffre recopié du cahier ou de `PROMPT.md`.
- Le test figé juge, il ne règle rien. Les réglages se choisissent en validation croisée.
- La coupe à la dernière phrase complète (`avis/nettoyage.py`) reste active partout.
- Aucun seuil abaissé, aucun `continue-on-error`, aucune valeur en dur dans un panneau, aucune capture fabriquée.
- Une barre manquée garde son vrai chiffre et s'explique dans `BILAN.md`.

## Périmètre
- Rien hors de ce dossier sauf `/tmp`. Pas de `sudo`, `curl | bash`, `git reset --hard`, `git clean`, `push --force`.
- Seul le projet Compose `avis` et le dépôt GitHub privé `avis-frauduleux` sont à nous.
- Aucun secret dans Git : `.env` est généré et ignoré.
- Ne jamais modifier les PDF fournis ni `PROMPT.md`.
- Machine modeste : `free -m` avant de démarrer un service, garder 1,5 Go libre.

## Méthode
- Une phase est finie quand sa preuve a été exécutée. Mettre à jour `ETAT.md`, un commit par étape, en français.
- Chaque choix tient en une ligne dans `DECISIONS.md`.
- Trois tentatives sur un blocage, puis la solution de repli la plus simple.

## Commandes
- `make up`, `make down`, `make neuf` (efface les volumes), `make rejouer` (remise à zéro rapide avant la soutenance)
- `make data`, `make train`, `make normal`, `make derive`, `make suivre`, `make demo`
- `make mesures`, `make bonus`, `make captures`, `make rapport`, `make test`, `make verifier`
- Tout s'exécute dans les conteneurs, sous `/app` ; le nom du dossier contient une espace, guillemets obligatoires.
