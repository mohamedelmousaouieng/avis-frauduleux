"""Quality gate : promouvoir ou refuser un candidat.

Usage : python -m avis.gate          juge le dernier candidat entraîné
        python -m avis.gate --ci     entraîne et juge sur l'échantillon de tests/ (GitHub Actions)
"""
import json
import sys

import numpy as np
import pandas as pd

from avis.config import (ECHANTILLON, GATE_F1_CI, GATE_F1_RECENT, GATE_F1_TEST, GATE_FAUSSES_ALERTES, GRAINE,
                         NOM_MODELE)


def decider(mesures):
    """Rend (promu, raison). Trois contrôles ; le dernier ne concerne que les réentraînements."""
    refus = []
    if mesures["f1_test"] < GATE_F1_TEST:
        refus.append(f"F1 de test {mesures['f1_test']:.3f} < {GATE_F1_TEST}")
    if mesures["fausses_alertes"] > GATE_FAUSSES_ALERTES:
        refus.append(f"fausses alertes {mesures['fausses_alertes']:.3f} > {GATE_FAUSSES_ALERTES}")
    if "f1_recent" in mesures:
        if mesures["f1_recent"] < GATE_F1_RECENT:
            refus.append(f"F1 récent {mesures['f1_recent']:.3f} < {GATE_F1_RECENT}")
        if mesures["f1_recent"] < mesures["f1_recent_service"]:
            refus.append(f"F1 récent {mesures['f1_recent']:.3f} < modèle en service {mesures['f1_recent_service']:.3f}")
    return not refus, "; ".join(refus) or "tous les contrôles sont passés"


def juger():
    """Applique la décision : version MLflow, alias @production et journal des promotions."""
    import mlflow
    from mlflow import MlflowClient

    from avis.base import ecrire, maintenant
    from avis.recents import CANDIDAT

    candidat = json.loads(CANDIDAT.read_text())
    client = MlflowClient()
    run = client.get_run(candidat["run_id"])
    mesures = run.data.metrics
    promu, raison = decider(mesures)
    version = None
    if promu:
        # Seuls les modèles promus entrent au registre : v1, v2 et v3 sont ceux qui ont servi.
        etiquettes = {"seuil_moderer": repr(mesures["seuil_moderer"]), "seuil_bloquer": repr(mesures["seuil_bloquer"]),
                      "origine": candidat["origine"], "f1_test": f"{mesures['f1_test']:.4f}"}
        version = int(mlflow.register_model(run.data.tags["modele_uri"], NOM_MODELE, tags=etiquettes).version)
        client.set_registered_model_alias(NOM_MODELE, "production", str(version))
    client.set_tag(run.info.run_id, "verdict", "promu" if promu else "refuse")
    client.set_tag(run.info.run_id, "raison", raison)
    ecrire("promotions", [{
        "decide_le": maintenant(), "origine": candidat["origine"], "run_id": run.info.run_id,
        "version_modele": version, "verdict": "promu" if promu else "refuse", "raison": raison,
        "f1_test": mesures["f1_test"], "fausses_alertes": mesures["fausses_alertes"],
        "f1_recent": mesures.get("f1_recent"), "f1_recent_service": mesures.get("f1_recent_service"),
        "etiquettes": int(mesures.get("etiquettes", 0)), "derive_id": candidat.get("derive_id"),
    }])
    print(f"{candidat['origine']} : {'promu, version ' + str(version) if promu else 'refusé'} ({raison})")


def juger_echantillon(df):
    """C3 : 60 % pour apprendre, 20 % pour le seuil, 20 % pour le test, sans groupe partagé."""
    from avis.modele import creer_modele, mesurer, noter, seuils

    groupes = df["groupe"].fillna("g" + df["texte_id"].astype(str))
    uniques = np.random.default_rng(GRAINE).permutation(np.sort(groupes.unique()))
    a, b = int(0.6 * len(uniques)), int(0.8 * len(uniques))
    appris, calibration, test = (df[groupes.isin(uniques[debut:fin])] for debut, fin in ((0, a), (a, b), (b, None)))
    modele = creer_modele().fit(appris["texte"], appris["faux"])
    moderer, _ = seuils(modele, calibration.loc[calibration["faux"] == 0, "texte"])
    return mesurer(test["faux"], noter(modele, test["texte"]), moderer)


if __name__ == "__main__":
    if "--ci" not in sys.argv:
        juger()
    else:
        from avis.registre import ecrire_resultat
        from avis.schema import valider

        mesure = juger_echantillon(valider(pd.read_parquet(ECHANTILLON)))
        print(f"F1 {mesure['f1']:.3f} (minimum {GATE_F1_CI}), fausses alertes {mesure['fausses_alertes']:.3f}")
        ecrire_resultat("ci", {"avis": 3000, "minimum": GATE_F1_CI, **mesure})
        if mesure["f1"] < GATE_F1_CI:
            sys.exit("quality gate : refusé")
        print("quality gate : accepté")
