"""Les DAG s'importent et gardent leur enchaînement."""
import pytest

pytest.importorskip("airflow")


@pytest.fixture(scope="module")
def dags():
    from dags import reentrainement, surveillance_derive

    return {module.__name__.split(".")[-1]: module for module in (reentrainement, surveillance_derive)}


def test_enchainement(dags):
    surveillance = dags["surveillance_derive"].declencher.dag
    assert [t.task_id for t in surveillance.topological_sort()] == [
        "recolter_etiquettes", "mesurer_derive", "etiquettes_pretes", "declencher_reentrainement"]
    reentrainement = dags["reentrainement"].juger.dag
    assert [t.task_id for t in reentrainement.topological_sort()] == [
        "compter_etiquettes", "preparer_valider_versionner", "entrainer", "quality_gate"]
