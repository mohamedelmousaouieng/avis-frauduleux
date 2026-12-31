import numpy as np
import pandas as pd
import pytest

from avis.config import ECHANTILLON, GATE_F1_CI
from avis.gate import decider, juger_echantillon
from avis.modele import motifs, seuil_conforme

BON = {"f1_test": 0.93, "fausses_alertes": 0.05}


def test_modele_initial_promu():
    assert decider(BON)[0]


@pytest.mark.parametrize("changement, raison", [
    ({"f1_test": 0.84}, "F1 de test"), ({"fausses_alertes": 0.08}, "fausses alertes"),
    ({"f1_recent": 0.55, "f1_recent_service": 0.1}, "F1 récent"),
    ({"f1_recent": 0.80, "f1_recent_service": 0.85}, "modèle en service"),
])
def test_refus_avec_la_raison(changement, raison):
    promu, texte = decider(BON | changement)
    assert not promu and raison in texte


def test_reentrainement_promu_s_il_egale_le_modele_en_service():
    assert decider(BON | {"f1_recent": 0.7, "f1_recent_service": 0.7})[0]


def test_seuil_conforme_tient_sa_promesse():
    hasard = np.random.default_rng(0)
    seuils = [seuil_conforme(hasard.random(200), 0.05) for _ in range(500)]
    assert np.mean(1 - np.array(seuils)) <= 0.05  # la part de vrais avis au-dessus du seuil


def test_etiquettes_melangees_refusees():
    """Le quality gate de la CI doit reconnaître un modèle qui n'a rien appris."""
    df = pd.read_parquet(ECHANTILLON)
    melange = df.assign(faux=np.random.default_rng(0).permutation(df["faux"]))
    assert juger_echantillon(melange)["f1"] < GATE_F1_CI


def test_motifs_lisibles():
    from avis.modele import creer_modele

    textes = ["the best thing ever made", "the best thing ever sold", "arrived broken sadly", "arrived late sadly"] * 5
    modele = creer_modele(n_jobs=None).fit(textes, [1, 1, 0, 0] * 5)
    assert "best" in motifs(modele, ["the best thing"])[0]


def test_echantillon_non_melange():
    """Né de la pull request de démonstration : des étiquettes mélangées doivent se voir dès les tests."""
    assert juger_echantillon(pd.read_parquet(ECHANTILLON))["f1"] >= GATE_F1_CI
