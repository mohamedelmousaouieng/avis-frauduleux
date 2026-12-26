# Avis frauduleux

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
make verifier    # contrôle les 20 points de la grille sur l'état réel
```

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
| `make rejouer` | Remettre à zéro avant une démonstration, sans refaire Optuna |

Le fichier `.env` est créé au premier lancement avec des secrets aléatoires. Il n'est jamais versionné.

## Résultats

<!--=mesures--><!--/-->

La version 1 détecte <!--=bots_1--><!--/--> des nouveaux bots, la version 2 <!--=bots_2--><!--/-->, la version 3
<!--=bots_3--><!--/-->. Le tableau est écrit par `make rapport` à partir de `resultats/`. Le détail est dans le
[rapport](docs/rapport.pdf), et les captures dans [docs/captures](docs/captures).

![Grafana après le second réentraînement](docs/captures/grafana-3-apres.png)

## Intégration continue

À chaque push : style, données (Pandera), tests, import des DAG et quality gate sur 3 000 avis. La
[pull request de démonstration](https://github.com/mohamedelmousaouieng/avis-frauduleux/pull/1) mélange les
étiquettes, puis les rétablit :

- run rouge : <!--=rouge--><!--/-->
- run vert : <!--=vert--><!--/-->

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
