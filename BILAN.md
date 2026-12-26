# Bilan

Tableau écrit par `make rapport` depuis `resultats/`. Aucune barre n'a été abaissée.

<!--=mesures--><!--/-->

## Comment lire ces mesures

- **De l'alerte au modèle en service** : du moment où la surveillance constate que les étiquettes sont prêtes au premier avis noté par la nouvelle version. `resultats/boucle.json` donne aussi la durée depuis la dernière étiquette posée, plus longue car elle comprend la mesure d'Evidently.
- **Délai** : jusqu'au dernier COMMIT du lot, la borne la plus sévère.
- **Vrais avis signalés à tort** : sur le test figé. Les valeurs relevées dans le flux sont aussi dans `resultats/boucle.json` ; elles portent sur moins d'avis et varient davantage.
- **Nouveaux bots détectés** : sur les faux DeepSeek du flux qu'aucune étiquette n'a touchés, les mêmes pour les trois versions.

## Barres manquées

@BARRES@

## Écarts avec le cahier des charges

- **1 500 puis 2 000 étiquettes** au lieu de 1 000 par réentraînement : choix expliqué dans `DECISIONS.md`.
- **Lots de 2 secondes** au lieu de 5 : la barre du délai est passée de 10 s à 3 s.
- **`make derive` à 10 avis par seconde** au lieu de 20 : à 20, les vrais avis jamais vus seraient épuisés avant l'arrivée de v2.
- **Alerte hors ligne** : <!--=derivees--><!--/--> fenêtres à moitié dérivées déclenchent l'alerte, contre 60 sur 60 pour le prototype du cahier. En direct, l'alerte arrive dès que la fenêtre suivante est assez dérivée. Je n'ai pas baissé le seuil de 0,2 : il évite les fausses alertes, <!--=normales--><!--/--> en trafic normal.
- **`TfidfVectorizer` accéléré** (`Vectoriseur`) : même résultat, vérifié par un test. Le processeur de ce PC, un i7-7500U à deux cœurs, ne tenait sinon ni le débit ni les 60 secondes.

La liste complète des choix est dans `DECISIONS.md`.

## Ce qui a mal tourné et ce que j'en ai fait

- **Générateur faux au départ** : tous ses avis étaient des textes de GPT-2, même les « vrais ». La surveillance de dérive l'a montré en sonnant sur du trafic normal. Corrigé, avec un test qui aurait trouvé l'erreur ; toutes les mesures ont été refaites ensuite.
- **Débit de 505 avis par seconde** à la première mesure correcte. Trois causes corrigées : comptage des n-grammes, lignes qui faisaient un aller-retour de trop entre Python et Java, flux des rafales trop gourmand.

## Ce qui reste à faire de ta main

1. **Donner l'accès au prof** : le dépôt est privé.
   `gh api -X PUT repos/mohamedelmousaouieng/avis-frauduleux/collaborators/IDENTIFIANT_DU_PROF`, ou `gh repo edit --visibility public --accept-visibility-change-consequences`.
2. **Relire les 60 erreurs** de `docs/erreurs.csv` : elles sont déjà classées. Tu dois pouvoir défendre ces catégories.
3. **Enregistrer la vidéo de secours** de 3 minutes, prévue par le cahier.
4. **Répéter avec `docs/COMPRENDRE.md`**, puis lancer `make rejouer` avant la soutenance.
5. **Laisser ouverte** la pull request n°1 : elle porte le run rouge et le run vert.
