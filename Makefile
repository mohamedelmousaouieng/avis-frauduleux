# Tout s'exécute dans les conteneurs. « make demo » suffit depuis un dépôt neuf.
SHELL := /bin/bash
OUTIL := docker compose run --rm --no-deps -T airflow
SERVICES := kafka mysql mlflow spark airflow grafana

.PHONY: up down neuf rejouer build data train train-rapide normal derive suivre boucle mesures bonus demo soutenance preuves test captures rapport verifier

.env:
	@while IFS= read -r l; do case "$$l" in \
	  UID=*) echo "UID=$$(id -u)";; \
	  *=a-generer) echo "$${l%%=*}=$$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')";; \
	  *) echo "$$l";; esac; done < .env.example > .env
	@chmod 600 .env && echo ".env créé avec des secrets aléatoires"

build: .env
	docker compose build airflow

up: build                       ## Démarrer tous les services
	docker compose up -d --wait $(SERVICES)

down: .env                      ## Arrêter, en gardant les données
	docker compose down

neuf: .env                      ## Tout effacer : conteneurs et volumes du projet
	docker compose down --volumes

data: build                     ## Préparer, valider et versionner les données
	$(OUTIL) bash -c "bash scripts/telecharger.sh && dvc repro && dvc push --quiet && dvc status"

train: up                       ## Optuna, comparaison, v1 promue, modèle saboté refusé
	docker compose exec -T airflow python -m avis.comparaison
	$(MAKE) --no-print-directory train-rapide

train-rapide: up                ## v1 et modèle saboté, avec les réglages déjà choisis
	docker compose exec -T airflow bash -c "python -m avis.entrainement initial && python -m avis.gate"
	docker compose exec -T airflow bash -c "python -m avis.entrainement sabote && python -m avis.gate"

normal: .env                    ## 1 200 avis normaux, 20 par seconde
	GENERATEUR_ARGS="--mode normal --n 1200 --debit 20" docker compose up -d --force-recreate generateur

derive: .env                    ## Les bots changent de style : 6 500 avis, 10 par seconde
	GENERATEUR_ARGS="--mode derive --n 6500 --debit 10" docker compose up -d --force-recreate generateur

suivre: .env                    ## Suivre la boucle jusqu'à la version 3
	python3 scripts/demo.py suivre

boucle: .env                    ## Normal puis dérive jusqu'à v3, quand v1 est déjà en service
	python3 scripts/demo.py boucle

mesures: .env                   ## Délai, débit et arrêts brutaux
	python3 scripts/mesures.py

bonus: .env                     ## Bots jamais vus, coût de la relecture
	docker compose exec -T airflow python -m scripts.bonus

demo: .env                      ## Toute la démonstration, depuis un dépôt neuf
	python3 scripts/demo.py tout

soutenance: .env                ## La démonstration en une commande, autant de fois que voulu
	@python3 scripts/soutenance.py

preuves: .env                   ## Revenir à l'état mesuré, dont le rapport cite les runs
	@python3 scripts/soutenance.py preuves

rejouer: neuf data              ## Remettre à zéro avant la soutenance, sans refaire Optuna
	$(MAKE) --no-print-directory train-rapide

test: build                     ## Rejouer la CI en local
	docker compose config --quiet
	$(OUTIL) bash scripts/ci.sh

captures: .env
	python3 scripts/captures.py

rapport: .env                   ## docs/rapport.pdf, chiffres injectés depuis resultats/
	python3 scripts/verifier.py liens
	docker compose exec -T airflow python -m scripts.rapport
	python3 scripts/captures.py pdf

verifier: .env                  ## Les 20 points de la grille, contrôlés sur l'état réel
	@python3 scripts/verifier.py
