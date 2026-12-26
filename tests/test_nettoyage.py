from avis.nettoyage import couper, nettoyer, repartir


def test_coupe_a_la_derniere_phrase_complete():
    assert couper("This is a very good book. I would not") == "This is a very good book."


def test_texte_court_ou_sans_phrase_garde():
    assert couper("Nice. and then it") == "Nice. and then it"
    assert couper("no punctuation at all here") == "no punctuation at all here"


def test_typographie_normalisee():
    assert nettoyer("It’s  “great” —\n really…") == 'It\'s "great" - really...'


def test_partage_stable_et_proportionne():
    parts = repartir(range(1000))
    assert parts == repartir(reversed(range(1000)))
    comptes = [list(parts.values()).count(p) for p in ("entrainement", "validation", "calibration", "test", "flux")]
    assert comptes == [500, 100, 100, 150, 150]
