# Avis frauduleux

**Auteur : Mohamed Elmousaoui**

[![CI](https://github.com/mohamedelmousaouieng/avis-frauduleux/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/mohamedelmousaouieng/avis-frauduleux/actions/workflows/ci.yml)

**In English.** This project detects fake product reviews in real time and keeps working when the bots change.
A generator sends reviews to Kafka. Spark Structured Streaming cleans, pseudonymises and scores each one with a
TF-IDF and logistic regression model, then writes an explained decision to MySQL.
Evidently compares the last 1,000 reviews with a reference window every minute.
When bots switch from GPT-2 to DeepSeek, detection drops from over 90% to a few percent and an alert fires.
A simulated moderator labels recent reviews, Airflow retrains the model, and a quality gate accepts or rejects it.
Spark picks up the new version from the MLflow registry without a restart.
Grafana shows the whole loop live, and GitHub Actions runs the same gate on every push.
Everything runs on one 12 GB laptop with a single command: `make demo`.
All figures below are measured by the code and stored in `resultats/`.

## Architecture

![Architecture](docs/architecture.svg)

| Service | Rôle | Adresse |
|---|---|---|
| `generateur` | Envoie des avis simulés, en mode normal ou dérive | lancé par `make normal` et `make derive` |
| `kafka` | Topic `avis.bruts`, 3 partitions, clé : le compte | localhost:9094 |
| `spark` | Valide, pseudonymise, score, décide ; compte les rafales par IP | – |
| `mysql` | Prédictions, étiquettes, dérive, promotions | localhost:3307 |
| `mlflow` | Runs, versions, alias `@production` | http://localhost:5000 |
| `airflow` | Surveillance de la dérive et réentraînement | http://localhost:8080 |
| `grafana` | Tableau de bord, 8 panneaux | http://localhost:3000 |

## Démarrer

Il faut Docker avec Compose, `make`, Python 3 et environ 6 Go de mémoire libre. Rien d'autre à installer.

```bash
make demo        # tout, depuis un dépôt neuf : données, modèles, trafic normal, dérive, v2 puis v3
make soutenance  # la même boucle, commentée, avec les pages qui s'ouvrent au bon moment
make verifier    # contrôle les 20 points de la grille sur l'état réel
```

`make soutenance` se rejoue autant de fois que voulu. Elle repart toujours du même point, la version 1 entraînée d'avance
et gardée dans `data/depart.tar`. Le trafic, l'alerte et les réentraînements ont vraiment lieu à chaque fois.

| Commande | Effet |
|---|---|
| `make up`, `make down` | Démarrer ou arrêter tous les services |
| `make data` | Télécharger, préparer, valider et versionner les données |
| `make train` | Optuna, comparaison, version 1 promue, modèle saboté refusé |
| `make normal`, `make derive` | Lancer le générateur dans l'un des deux modes |
| `make suivre` | Afficher alertes et promotions au fil de l'eau |
| `make mesures` | Mesurer le délai, le débit et la résistance aux arrêts brutaux |
| `make bonus` | Bots jamais vus et coût de la relecture |
| `make test` | Rejouer la CI en local |
| `make rapport`, `make captures` | Refaire le PDF et les captures |
| `make preuves` | Remettre l'état qui a donné les mesures publiées, avec les runs MLflow cités par le rapport |
| `make rejouer` | Remettre à zéro, version 1 en service, sans refaire Optuna |

Le fichier `.env` est créé au premier lancement avec des secrets aléatoires. Il n'est jamais versionné.

## Résultats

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

La version 1 détecte <!--=bots_1-->3,0 %<!--/--> des nouveaux bots, la version 2 <!--=bots_2-->80,4 %<!--/-->, la version 3
<!--=bots_3-->90,9 %<!--/-->. Le tableau est écrit par `make rapport` à partir de `resultats/`. Le détail est dans le
[rapport](docs/rapport.pdf), et les captures dans [docs/captures](docs/captures).

![Grafana après le second réentraînement](docs/captures/grafana-3-apres.png)

## Intégration continue

À chaque push : style, données (Pandera), tests, import des DAG et quality gate sur 3 000 avis. La
[pull request de démonstration](https://github.com/mohamedelmousaouieng/avis-frauduleux/pull/2) mélange les
étiquettes, puis les rétablit :

- run rouge : <!--=rouge-->https://github.com/mohamedelmousaouieng/avis-frauduleux/actions/runs/53024579345<!--/-->
- run vert : <!--=vert-->https://github.com/mohamedelmousaouieng/avis-frauduleux/actions/runs/53024600132<!--/-->

## Limites

- **Simulé** : les adresses IP, les comptes et le modérateur. Le modérateur lit la vraie réponse et ne se trompe jamais.
- La démonstration ne montre que deux générateurs de faux avis, GPT-2 puis DeepSeek, en anglais.
- Les 5 % de fausses alertes sont une moyenne, valable tant que les vrais clients gardent leur style.
- IP et comptes sont pseudonymisés avant l'écriture en base, pas anonymisés ; Kafka garde les originaux.
- Airflow et Grafana s'ouvrent sans mot de passe, sur 127.0.0.1 seulement : à ne pas exposer.

## Sources

- Salminen, Kandpal, Kamel, Jung et Jansen (2022), *Creating and detecting fake reviews of online products*, Journal of
  Retailing and Consumer Services 64, 102771. Données : [osf.io/tyue9](https://osf.io/tyue9).
- Flowerly, *Modern Fake Reviews*, licence CC-BY-4.0 :
  [huggingface.co/datasets/Flowerly/modern-fake-reviews](https://huggingface.co/datasets/Flowerly/modern-fake-reviews).
- Les deux jeux avec la colonne `source_group` : [github.com/PurplexyFlower/Fake-review](https://github.com/PurplexyFlower/Fake-review).

Pour comprendre le code et préparer la soutenance : [docs/COMPRENDRE.md](docs/COMPRENDRE.md). Les choix et leurs
raisons : [DECISIONS.md](DECISIONS.md).
