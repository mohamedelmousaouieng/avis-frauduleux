# Bilan

Tableau écrit par `make rapport` depuis `resultats/`. Aucune barre n'a été abaissée.

<!--=mesures-->

| Mesure | Barre exigée | Mesuré ici | Barre | Source |
|---|---|---|---|---|
| F1 de test, modèle initial | ≥ 0,92 | **0,935** | tenue | `resultats/boucle.json` |
| F1 de test après réentraînement | ≥ 0,90 | **0,919 et 0,915 (v2, v3)** | tenue | `resultats/boucle.json` |
| Nouveaux bots détectés, 1er réentraînement (1 500 étiquettes) | ≥ 77 % | **80,4 %** | tenue | `resultats/boucle.json` |
| Nouveaux bots détectés, 2e réentraînement (3 500 étiquettes) | ≥ 88 % | **90,9 %** | tenue | `resultats/boucle.json` |
| Vrais avis signalés à tort (test, v1, v2, v3) | 4 à 6 % | **5,5 % ; 5,5 % ; 5,0 %** | tenue | `resultats/boucle.json` |
| Délai p95 à 20 avis/s | ≤ 3 s | **2,55 s** | tenue | `resultats/delai.json` |
| Débit de scoring, écriture MySQL comprise | ≥ 1 200 avis/s | **1 568 avis/s** | tenue | `resultats/debit.json` |
| Arrêt brutal de Spark, puis de Kafka | 5 000 sur 5 000 | **5 000 sur 5 000, 0 doublon** | tenue | `resultats/panne.json` |
| De l'alerte (étiquettes prêtes) au modèle en service | ≤ 60 s | **49 s et 52 s (v2, v3)** | tenue | `resultats/boucle.json` |
| F1 du quality gate de la CI, 3 000 avis | ≥ 0,80 | **0,867** | tenue | `resultats/ci.json` |

<!--/-->

## Comment lire ces mesures

- **De l'alerte au modèle en service** : du moment où la surveillance constate que les étiquettes sont prêtes au premier avis noté par la nouvelle version : <!--=service_2-->49 s<!--/--> et <!--=service_3-->52 s<!--/-->. **Lecture plus sévère** : depuis la dernière étiquette posée, donc avec la mesure d'Evidently en plus, il faut <!--=strict_2-->60 s<!--/--> et <!--=strict_3-->62 s<!--/-->, à la limite de la barre de 60 s ou juste au-dessus.
- **Délai** : jusqu'au dernier COMMIT du lot, la borne la plus sévère.
- **Vrais avis signalés à tort** : sur le test figé. Les valeurs relevées dans le flux sont aussi dans `resultats/boucle.json` ; elles portent sur moins d'avis et varient davantage.
- **Nouveaux bots détectés** : sur les faux DeepSeek du flux qu'aucune étiquette n'a touchés, les mêmes pour les trois versions.

## Barres manquées

Aucune des dix, avec les définitions ci-dessus. Trois marges sont minces :

- **De l'alerte au modèle en service** : voir la lecture plus sévère ci-dessus. L'entraînement prend l'essentiel du temps, sur un processeur à deux cœurs que Spark, Kafka et Airflow se partagent. Avec d'autres programmes ouverts, la barre peut être dépassée.
- **Vrais avis signalés à tort** : proche de 6 % pour v1 et v2. Le seuil vise 5 % en moyenne ; un tirage donné s'en écarte un peu.
- **Délai p95** : un avis attend déjà jusqu'à 2 s le lot suivant.

## Écarts avec le cahier des charges

- **1 500 puis 2 000 étiquettes** au lieu de 1 000 par réentraînement : choix expliqué dans `DECISIONS.md`.
- **Lots de 2 secondes** au lieu de 5 : la barre du délai est passée de 10 s à 3 s.
- **`make derive` à 10 avis par seconde** au lieu de 20 : à 20, les vrais avis jamais vus seraient épuisés avant l'arrivée de v2.
- **Alerte hors ligne** : <!--=derivees-->49 sur 60<!--/--> fenêtres à moitié dérivées déclenchent l'alerte, contre 60 sur 60 pour le prototype du cahier. En direct, l'alerte arrive dès que la fenêtre suivante est assez dérivée. Je n'ai pas baissé le seuil de 0,2 : il évite les fausses alertes, <!--=normales-->0 sur 60<!--/--> en trafic normal. Avec une référence de 1 000 avis, comme après une promotion : <!--=derivees_promotion-->50 sur 60<!--/--> et <!--=normales_promotion-->0 sur 60<!--/-->.
- **`TfidfVectorizer` accéléré** (`Vectoriseur`) : même résultat, vérifié par un test. Le processeur de ce PC, un i7-7500U à deux cœurs, ne tenait sinon ni le débit ni les 60 secondes.

La liste complète des choix est dans `DECISIONS.md`.

## Ce qui a mal tourné et ce que j'en ai fait

- **Générateur faux au départ** : tous ses avis étaient des textes de GPT-2, même les « vrais ». La surveillance de dérive l'a montré en sonnant sur du trafic normal. Corrigé, avec un test qui aurait trouvé l'erreur ; toutes les mesures ont été refaites ensuite.
- **Débit de 505 avis par seconde** à la première mesure correcte (essai de mise au point, non gardé dans `resultats/`). Trois causes corrigées : comptage des n-grammes, lignes qui faisaient un aller-retour de trop entre Python et Java, flux des rafales trop gourmand.

- **Détection sous-estimée hors ligne** : je l'avais d'abord mesurée sur les textes restés sans étiquette à la fin. Or le modérateur relit tous les avis signalés : il ne restait que les ratés du modèle. L'échantillon s'arrête maintenant à la dernière promotion, et le résultat rejoint celui du flux.

## Preuve du clone neuf

`make demo` a réussi le 26 décembre 2026 dans un clone de GitHub, volumes Docker effacés, en 26 minutes : v1 promue, modèle saboté refusé, alerte, v2 puis v3 sans intervention. L'image Docker était déjà construite : une machine vierge doit en plus la télécharger et la construire, durée que je n'ai pas mesurée. Ce clone portait sur le commit `cc8722b`. Depuis, `make demo` a gardé les mêmes étapes ; ont changé le calcul des résultats, le rapport et les captures. Les mesures du tableau viennent d'une seconde exécution complète, faite dans le dossier du projet.

## Ce qui reste à faire de ta main

1. **Donner l'accès au prof** : le dépôt est privé.
   `gh api -X PUT repos/mohamedelmousaouieng/avis-frauduleux/collaborators/IDENTIFIANT_DU_PROF`, ou `gh repo edit --visibility public --accept-visibility-change-consequences`.
2. **Relire les 60 erreurs** de `docs/erreurs.csv` : elles sont déjà classées. Tu dois pouvoir défendre ces catégories.
3. **Enregistrer la vidéo de secours** de 3 minutes, prévue par le cahier.
4. **Répéter avec `docs/COMPRENDRE.md`**, puis lancer `make rejouer` avant la soutenance.
5. **Laisser ouverte** la pull request n°1 : elle porte le run rouge et le run vert.
