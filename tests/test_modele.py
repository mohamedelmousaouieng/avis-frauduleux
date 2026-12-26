import numpy as np
import pandas as pd
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer

from avis.config import ECHANTILLON
from avis.modele import Vectoriseur


@pytest.mark.parametrize("options", [
    {"ngram_range": (1, 3), "min_df": 2, "token_pattern": r"\w+|[^\w\s]"},
    {"analyzer": "char", "ngram_range": (2, 4), "min_df": 5, "max_features": 20_000},
])
def test_vectoriseur_rapide_identique_a_scikit_learn(options):
    textes = pd.read_parquet(ECHANTILLON)["texte"]
    options = {**options, "sublinear_tf": True, "lowercase": False, "dtype": np.float32}
    lent, rapide = TfidfVectorizer(**options), Vectoriseur(**options)
    appris, nouveaux = textes[:1500], [*textes[1500:2000], "", "a", "ok", "日本 inconnu 🙂 é"]
    assert abs(lent.fit_transform(appris) - rapide.fit_transform(appris)).max() < 1e-6
    assert lent.vocabulary_ == rapide.vocabulary_
    assert abs(lent.transform(nouveaux) - rapide.transform(nouveaux)).max() < 1e-6
