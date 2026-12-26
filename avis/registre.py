"""MLflow : expérience, version en service et relecture des modèles."""
import json
import logging
import tempfile
import warnings
from pathlib import Path

import cloudpickle
import mlflow
import pandas as pd
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException

from avis.base import maintenant
from avis.config import NOM_MODELE, RESULTATS

EXPERIENCE = "avis-frauduleux"
logging.getLogger("mlflow").setLevel(logging.ERROR)
warnings.filterwarnings("ignore", module="mlflow")


def ouvrir_experience():
    mlflow.set_experiment(EXPERIENCE)


def enregistrer_modele(modele, reference=None):
    """Range le modèle (et la référence d'Evidently) dans le run ouvert. Rien n'est encore promu."""
    # Pas de processus supplémentaires dans les workers Spark.
    modele.set_params(featureunion__n_jobs=None)
    # Dépendances données : sinon MLflow recharge le modèle dans un second processus pour les deviner (17 s).
    info = mlflow.sklearn.log_model(modele, name="modele", serialization_format="cloudpickle",
                                    pip_requirements="requirements.txt")
    mlflow.set_tag("modele_uri", info.model_uri)
    if reference is not None:
        with tempfile.TemporaryDirectory() as dossier:
            chemin = Path(dossier) / "reference.parquet"
            reference.to_parquet(chemin, index=False)
            mlflow.log_artifact(str(chemin))


def version_en_service():
    """Version MLflow derrière l'alias @production, ou None."""
    try:
        return MlflowClient().get_model_version_by_alias(NOM_MODELE, "production")
    except MlflowException as erreur:
        if erreur.error_code in ("RESOURCE_DOES_NOT_EXIST", "INVALID_PARAMETER_VALUE"):
            return None
        raise


def telecharger(version, dossier):
    """Copie une version sur le disque local, une seule fois. Rend le chemin du modèle."""
    cible = Path(dossier) / str(version)
    if not (cible / "complet").exists():
        mlflow.artifacts.download_artifacts(f"models:/{NOM_MODELE}/{version}", dst_path=str(cible))
        (cible / "complet").touch()
    return str(cible)


def charger(chemin):
    with open(next(Path(chemin).rglob("model.pkl")), "rb") as fichier:
        return cloudpickle.load(fichier)


def charger_version(version):
    with tempfile.TemporaryDirectory() as dossier:
        return charger(telecharger(version, dossier))


def lire_reference(version):
    """Fenêtre de référence d'Evidently, rangée avec la version : elle change à chaque promotion."""
    with tempfile.TemporaryDirectory() as dossier:
        run = MlflowClient().get_model_version(NOM_MODELE, str(version)).run_id
        return pd.read_parquet(mlflow.artifacts.download_artifacts(
            run_id=run, artifact_path="reference.parquet", dst_path=dossier))


def ecrire_resultat(nom, contenu):
    """Tout chiffre du README et du rapport vient d'un de ces fichiers."""
    RESULTATS.mkdir(exist_ok=True)
    contenu = {"mesure_le": maintenant().isoformat(timespec="seconds") + "Z", **contenu}
    (RESULTATS / f"{nom}.json").write_text(json.dumps(contenu, indent=2, ensure_ascii=False) + "\n")
