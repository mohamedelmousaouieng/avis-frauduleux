"""Bonus : détection de bots jamais vus, et coût de la relecture. Lancé dans le conteneur airflow."""
import mlflow
import numpy as np
import pandas as pd

from avis import registre
from avis.config import ALPHA_MODERER
from avis.entrainement import reglages
from avis.modele import creer_modele, lire_partie, mesurer, noter, seuil_conforme
from avis.recents import etiquettes_recentes
from scripts.resultats import deepseek_jamais_etiquetes, versions


def bots_jamais_vus():
    """GLM et LFM n'apparaissent dans aucun entraînement : ce sont des générateurs inconnus."""
    jeux = {auteur: lire_partie("flux", [auteur])["texte"] for auteur in ("glm", "lfm")}
    lignes = []
    for v in versions():
        modele, seuil = registre.charger_version(v.version), float(v.tags["seuil_moderer"])
        lignes.append({"version": int(v.version),
                       **{auteur: float((noter(modele, textes) > seuil).mean()) for auteur, textes in jeux.items()}})
        print(lignes[-1], flush=True)
    registre.ecrire_resultat("bots_inconnus", {"textes": {a: len(t) for a, t in jeux.items()}, "versions": lignes})


def cout_de_la_relecture(tailles=(200, 500, 1000, 1500, 2000, 2750, 3500)):
    """Réentraîne avec les n premières étiquettes reçues, dans l'ordre d'arrivée."""
    base, test, calibration = lire_partie("entrainement"), lire_partie("test"), lire_partie("calibration", ["humain"])
    nouveaux = deepseek_jamais_etiquetes()["texte"]
    recentes = etiquettes_recentes().sort_values("event_time")
    registre.ouvrir_experience()
    points = []
    with mlflow.start_run(run_name="cout-de-la-relecture"):
        mlflow.set_tag("type", "bonus")
        for taille in tailles:
            lot = recentes.head(taille)
            appris = lot[lot["role"] == "entrainement"]
            poids = np.r_[np.ones(len(base)), np.full(len(appris), 40.0 if taille < 2500 else 20.0)]
            modele = creer_modele(**reglages()).fit(
                pd.concat([base["texte"], appris["texte"]]), np.r_[base["faux"], appris["faux"]],
                logisticregression__sample_weight=poids)
            seuil = seuil_conforme(noter(modele, calibration["texte"]), ALPHA_MODERER)
            points.append({"etiquettes": len(lot), "nouveaux_bots_detectes": float((noter(modele, nouveaux) > seuil).mean()),
                           "f1_test": mesurer(test["faux"], noter(modele, test["texte"]), seuil)["f1"]})
            mlflow.log_metric("nouveaux_bots_detectes", points[-1]["nouveaux_bots_detectes"], step=taille)
            print(points[-1], flush=True)
    registre.ecrire_resultat("cout_relecture", {"textes_testes": len(nouveaux), "points": points})


if __name__ == "__main__":
    bots_jamais_vus()
    cout_de_la_relecture()
