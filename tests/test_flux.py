import pytest

from avis.vie_privee import masquer, pseudonyme, pseudonyme_sql
from flux.moderateur import choisir, role


def test_pseudonyme_stable_et_sans_l_original():
    assert pseudonyme("192.0.2.17", "cle") == pseudonyme("192.0.2.17", "cle")
    assert pseudonyme("192.0.2.17", "cle") != pseudonyme("192.0.2.17", "autre")
    assert len(pseudonyme("192.0.2.17", "cle")) == 64


def test_meme_pseudonyme_en_python_et_en_spark(monkeypatch):
    pyspark = pytest.importorskip("pyspark.sql")
    monkeypatch.setenv("CLE_HMAC", "une-cle")
    spark = pyspark.SparkSession.builder.master("local[1]").config("spark.ui.enabled", "false").getOrCreate()
    ligne = spark.createDataFrame([("192.0.2.17",)], "ip string").select(pseudonyme_sql("ip")).first()
    spark.stop()
    assert ligne[0] == pseudonyme("192.0.2.17")


def test_message_rejete_sans_ip_ni_compte():
    assert masquer('{"account_id": "u_00412", "ip": "192.0.2.17"') == '{"account_id": "***", "ip": "***"'


def test_role_definitif_70_30():
    roles = [role(f"n-42-{i:06d}") for i in range(5000)]
    assert roles[0] == role("n-42-000000")
    assert roles.count("entrainement") / 5000 == pytest.approx(0.70, abs=0.02)


def test_relecture_ordinaire_puis_campagne():
    avis = [{"review_id": f"x{i}", "decision": "bloquer" if i < 50 else "publier"} for i in range(1000)]
    ordinaire = choisir(avis, None)
    assert sum(origine == "signale" for _, origine, _ in ordinaire) == 50
    assert 60 < sum(origine == "hasard" for _, origine, _ in ordinaire) < 130
    assert len(choisir(avis, {"objectif": 1500, "recues": 1200})) == 300
