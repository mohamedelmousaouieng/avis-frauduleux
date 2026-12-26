"""Lancé dans le conteneur du navigateur : ouvre chaque page reçue sur l'entrée standard et la capture."""
import json
import sys

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    navigateur = p.chromium.launch()
    for travail in json.load(sys.stdin):
        page = navigateur.new_page(viewport={"width": 1500, "height": travail.get("hauteur", 1000)}, locale="fr-FR")
        page.goto(travail["url"], wait_until="load", timeout=90_000)
        if "pdf" in travail:
            page.pdf(path=travail["pdf"], format="A4", print_background=True, prefer_css_page_size=True)
        else:
            page.wait_for_timeout(12_000)  # Grafana, Airflow et MLflow dessinent après le chargement
            page.screenshot(path=travail["fichier"])
        print(travail.get("pdf") or travail["fichier"])
        page.close()
    navigateur.close()
