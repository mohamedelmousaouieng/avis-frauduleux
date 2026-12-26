"""Entraîne un candidat, le mesure et le range dans MLflow. La décision revient à avis.gate.

Usage : python -m avis.entrainement initial | sabote | recents
"""
import json
import sys
import time

import mlflow
import numpy as np
import pandas as pd

from avis import recents, registre
from avis.config import FENETRE, GRAINE, RESULTATS
from avis.modele import creer_modele, descripteurs, lire_partie, mesurer, noter, seuils


def reglages():
    """Réglages choisis en validation croisée par avis.comparaison ; sinon ceux de la recette."""
    fichier = RESULTATS / "optuna.json"
    return json.loads(fichier.read_text())["retenus"] if fichier.exists() else {}


def table_reference(textes, notes, scores):
    return descripteurs(textes).assign(note=np.asarray(notes, dtype=float), score=scores)


def entrainer(origine):
    debut = time.time()
    base = lire_partie("entrainement")
    textes, faux = base["texte"], base["faux"].to_numpy()
    options, etiquettes, demande = {}, None, {}

    if origine == "sabote":  # étiquettes mélangées : le quality gate doit refuser ce modèle
        faux = np.random.default_rng(GRAINE).permutation(faux)
    if origine == "recents":
        etiquettes, demande = recents.relire()
        appris = etiquettes[etiquettes["role"] == "entrainement"]
        textes = pd.concat([textes, appris["texte"]])
        faux = np.concatenate([faux, appris["faux"]])
        # Peu d'étiquettes récentes : chacune pèse plus lourd face aux 20 000 avis anciens.
        poids = 40 if len(etiquettes) < 2500 else 20
        options["logisticregression__sample_weight"] = np.where(np.arange(len(faux)) < len(base), 1.0, poids)

    parametres = reglages()
    modele = creer_modele(**parametres).fit(textes, faux, **options)
    calibration, test = lire_partie("calibration", ["humain"]), lire_partie("test")
    moderer, bloquer = seuils(modele, calibration["texte"])
    resultat = mesurer(test["faux"], noter(modele, test["texte"]), moderer)
    mesures = {"f1_test": resultat["f1"], "rappel_test": resultat["rappel"],
               "fausses_alertes": resultat["fausses_alertes"],
               "seuil_moderer": moderer, "seuil_bloquer": bloquer}

    if origine == "recents":
        # Contrôle : 30 % des étiquettes, jamais apprises par aucun des deux modèles.
        controle = etiquettes[etiquettes["role"] == "controle"]
        service = registre.version_en_service()
        ancien = registre.charger_version(service.version)
        mesures["f1_recent"] = mesurer(controle["faux"], noter(modele, controle["texte"]), moderer)["f1"]
        mesures["f1_recent_service"] = mesurer(
            controle["faux"], noter(ancien, controle["texte"]), float(service.tags["seuil_moderer"]))["f1"]
        mesures["etiquettes"] = len(etiquettes)
        # La fenêtre récente devient la référence, sans les avis appris : leurs scores sont trop sûrs.
        fenetre = recents.fenetre_non_apprise(FENETRE)
    else:
        # Référence de départ : la validation, ramenée à 20 % de faux comme le trafic normal.
        validation = lire_partie("validation")
        vrais = validation[validation["faux"] == 0]
        fenetre = pd.concat([vrais, validation[validation["faux"] == 1].sample(len(vrais) // 4, random_state=GRAINE)])

    reference = table_reference(fenetre["texte"], fenetre["note"], noter(modele, fenetre["texte"]))
    registre.ouvrir_experience()
    with mlflow.start_run(run_name=f"candidat-{demande.get('origine', origine)}") as run:
        mlflow.log_params({**parametres, "avis_appris": len(faux), "origine": demande.get("origine", origine)})
        mlflow.log_metrics(mesures)
        mlflow.set_tags({"type": "candidat", **{k: str(v) for k, v in demande.items()}})
        registre.enregistrer_modele(modele, reference)
        mlflow.log_metric("duree_s", time.time() - debut)
    print(json.dumps({"run_id": run.info.run_id, **mesures}, indent=2))
    return run.info.run_id


if __name__ == "__main__":
    recents.noter_candidat(entrainer(sys.argv[1]), sys.argv[1])
