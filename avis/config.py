"""Réglages du projet, tous au même endroit."""
import os
from pathlib import Path

GRAINE = 42

# Données
BRUT = Path("data/brut")
PREPARE = Path("data/prepare/avis.parquet")
ECHANTILLON = Path("tests/echantillon.parquet")
PARTS = {"entrainement": 0.50, "validation": 0.10, "calibration": 0.10, "test": 0.15, "flux": 0.15}

# Modèle et quality gate
NOM_MODELE = "avis"
ALPHA_MODERER = 0.05  # 5 % des vrais avis au-dessus du seuil « modérer »
ALPHA_BLOQUER = 0.01
GATE_F1_TEST = 0.85
GATE_FAUSSES_ALERTES = 0.07
GATE_F1_RECENT = 0.60
GATE_F1_CI = 0.80

# Dérive et étiquettes
FENETRE = 1000
FENETRE_MIN = 500
SEUIL_DISTANCE = 0.2
SEUIL_PART = 0.5
PAUSE_ALERTES_MIN = 30
TAUX_RELECTURE = 0.10
ETIQUETTES_ALERTE = 1500  # premier réentraînement
ETIQUETTES_SUIVANTES = 2000  # réentraînement suivant
PART_ENTRAINEMENT = 0.70

# Flux
TOPIC = "avis.bruts"
KAFKA = os.getenv("KAFKA_SERVEUR", "kafka:9092")
RESULTATS = Path("resultats")
