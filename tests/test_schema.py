import pandas as pd
import pytest

from avis.config import ECHANTILLON
from avis.schema import valider


def tableau(**colonnes):
    return pd.DataFrame({"texte": ["Good.", "Bad."], "note": [5, 1], "faux": [0, 1], **colonnes})


def test_echantillon_valide():
    echantillon = valider(pd.read_parquet(ECHANTILLON))
    assert len(echantillon) == 3000
    assert echantillon["faux"].mean() == 0.5


@pytest.mark.parametrize("abime, raison", [
    ({"note": [5, 9]}, "note"), ({"texte": ["", "ok"]}, "texte"), ({"faux": [0, 2]}, "faux"),
    ({"texte": ["x" * 20_001, "ok"]}, "texte"),
])
def test_refus_avec_la_raison(abime, raison):
    with pytest.raises(ValueError, match=raison):
        valider(tableau(**abime))


def test_refus_si_un_texte_est_dans_deux_parties():
    with pytest.raises(ValueError, match="commun"):
        valider(tableau(texte=["Same.", "Same."], partie=["entrainement", "test"]))
