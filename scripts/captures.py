"""Captures d'écran et PDF, par un navigateur sans écran dans un conteneur.

Usage : python3 scripts/captures.py        les captures de docs/captures/
        python3 scripts/captures.py pdf    docs/rapport.pdf, depuis data/rapport.html
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

from commun import RACINE, compose, lancer, valeur

IMAGE = "mcr.microsoft.com/playwright/python:v1.66.1-noble"


def naviguer(travaux):
    reseau = json.loads(lancer("docker", "inspect", compose("ps", "-q", "mysql").strip()))[0]["NetworkSettings"]["Networks"]
    script = "pip install --quiet --user --break-system-packages playwright==1.66.1 && python scripts/navigateur.py"
    print(lancer("docker", "run", "--rm", "-i", "--ipc=host", "--network", next(iter(reseau)), "-e", "HOME=/tmp",
                 "--user", f"{os.getuid()}:{os.getgid()}", "-v", f"{RACINE}:/app", "-w", "/app", IMAGE,
                 "bash", "-c", script, input=json.dumps(travaux)))


def instant(requete):
    texte = valeur(requete)
    return datetime.fromisoformat(texte).replace(tzinfo=timezone.utc) if texte else None


def vues():
    """Grafana relit ses propres données : chaque capture montre la période réelle, pas une reconstitution."""
    derive = instant("SELECT MIN(event_time) AS t FROM predictions WHERE review_id LIKE 'd-42-%'")
    v2 = instant("SELECT MIN(scored_at) AS t FROM predictions WHERE version_modele = 2")
    v3 = instant("SELECT MIN(scored_at) AS t FROM predictions WHERE version_modele = 3")
    fin = instant("SELECT MAX(event_time) AS t FROM predictions WHERE review_id LIKE 'd-42-%'")
    debut = instant("SELECT MIN(event_time) AS t FROM predictions WHERE review_id LIKE 'n-42-%'") - timedelta(seconds=20)
    ms = lambda t: int(t.timestamp() * 1000)  # noqa: E731
    fins = {"1-avant": derive, "2-pendant": v2 - timedelta(seconds=2), "3-apres": min(fin, v3 + timedelta(minutes=4))}
    grafana = [{"url": f"http://grafana:3000/d/avis/avis-frauduleux?from={ms(debut)}&to={ms(t)}&kiosk&theme=light",
                "fichier": f"docs/captures/grafana-{nom}.png", "hauteur": 1260} for nom, t in fins.items()]
    filtre = "tags.type%20%3D%20%27candidat%27"
    return grafana + [
        {"url": "http://airflow:8080/dags/reentrainement", "fichier": "docs/captures/airflow-reentrainement.png", "hauteur": 900},
        {"url": "http://airflow:8080/dags/surveillance_derive", "fichier": "docs/captures/airflow-surveillance.png", "hauteur": 900},
        {"url": f"http://mlflow:5000/#/experiments/1/runs?searchFilter={filtre}", "fichier": "docs/captures/mlflow-runs.png", "hauteur": 900},
        {"url": "http://mlflow:5000/#/models/avis", "fichier": "docs/captures/mlflow-versions.png", "hauteur": 900},
    ]


if __name__ == "__main__":
    if "pdf" in sys.argv:
        naviguer([{"url": "file:///app/data/rapport.html", "pdf": "docs/rapport.pdf"}])
    else:
        naviguer(vues())
