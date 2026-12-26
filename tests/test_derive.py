import numpy as np
import pandas as pd
import pytest

from avis.derive import comparer, depasse


@pytest.mark.parametrize("lignes", [1000, 2500])
def test_distance_et_non_p_valeur_quelle_que_soit_la_reference(lignes):
    """À 1 000 lignes de référence ou moins, Evidently choisit seul un test : 1 voudrait dire « identique »."""
    scores = np.random.default_rng(42).beta(1, 4, lignes)
    reference = pd.DataFrame({"note": np.tile([1.0, 2, 3, 4, 5], lignes // 5), "score": scores})
    decalee = reference.assign(score=scores + scores.std())
    assert comparer(reference, reference) == (0, 0)
    assert comparer(decalee, reference)[0] == pytest.approx(1, abs=0.01)
    assert not depasse(*comparer(reference, reference)) and depasse(*comparer(decalee, reference))
