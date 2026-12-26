import itertools
import json

import pandas as pd
import pytest

from flux.generateur import empreinte, encoder, suite


@pytest.fixture
def stock():
    lignes = [(a, i) for a, n in (("humain", 1200), ("gpt2", 100), ("deepseek", 300)) for i in range(n)]
    return pd.DataFrame({
        "texte_id": range(len(lignes)), "texte": [f"{a} review {i}." for a, i in lignes], "note": 5,
        "categorie": "Books_5", "auteur": [a for a, _ in lignes]})


def test_meme_graine_meme_empreinte(stock):
    assert empreinte("normal", 42, 500, stock) == empreinte("normal", 42, 500, stock)
    assert empreinte("normal", 42, 500, stock) != empreinte("normal", 43, 500, stock)
    assert empreinte("normal", 42, 500, stock) != empreinte("derive", 42, 500, stock)


@pytest.mark.parametrize("mode, part, auteur", [("normal", 0.2, "gpt2"), ("derive", 0.4, "deepseek")])
def test_part_et_auteur_des_faux(stock, mode, part, auteur):
    verites = [v for _, v, _ in itertools.islice(suite(mode, 42, stock), 5000)]
    assert abs(sum(v["faux"] for v in verites) / 5000 - part) < 0.04
    assert {v["auteur"] for v in verites if v["faux"]} == {auteur, "invalide"}
    assert {v["auteur"] for v in verites if not v["faux"]} == {"humain", "invalide"}


def test_evenement_sans_la_reponse(stock):
    evenement, _, _ = next(suite("derive", 42, stock))
    message = json.loads(encoder(evenement, None, "2026-12-26T00:00:00Z"))
    assert set(message) == {"review_id", "event_time", "account_id", "ip", "product_id", "category", "rating", "text"}


def test_un_pour_cent_invalide(stock):
    defauts = [d for _, _, d in itertools.islice(suite("normal", 42, stock), 5000) if d]
    assert 25 < len(defauts) < 80
    assert set(defauts) == {"note", "texte", "json", "date"}


def test_reprises_signalees(stock):
    verites = [v for _, v, _ in itertools.islice(suite("normal", 42, stock), 1500)]
    vus = set()
    for v in verites:
        if v["auteur"] != "invalide":
            assert v["reprise"] == int(v["texte_id"] in vus)
            vus.add(v["texte_id"])
