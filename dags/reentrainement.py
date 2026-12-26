"""O2 : réentraîner sur alerte et chaque nuit à 2 h, puis promouvoir ou refuser. Aucun calcul ici."""
from datetime import datetime

from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.operators.python import ShortCircuitOperator
from airflow.sdk import DAG


def assez_d_etiquettes(dag_run):
    """Sur alerte, le compte est déjà fait. La nuit, on s'arrête proprement s'il n'y a rien de nouveau."""
    from avis.config import ETIQUETTES_ALERTE
    from avis.derive import etiquettes_nouvelles

    return bool((dag_run.conf or {}).get("derive_id")) or etiquettes_nouvelles() >= ETIQUETTES_ALERTE


ORIGINE = "{{ (dag_run.conf or {}).get('origine', 'nuit') }} {{ (dag_run.conf or {}).get('derive_id', '') }}"

with DAG(
    "reentrainement", start_date=datetime(2026, 12, 1), catchup=False, max_active_runs=1, schedule="0 2 * * *",
    default_args={"cwd": "/app"}, tags=["avis"],
):
    compter = ShortCircuitOperator(task_id="compter_etiquettes", python_callable=assez_d_etiquettes)
    preparer = BashOperator(task_id="preparer_valider_versionner", bash_command=f"python -m avis.recents {ORIGINE}")
    entrainer = BashOperator(task_id="entrainer", bash_command="python -m avis.entrainement recents")
    juger = BashOperator(task_id="quality_gate", bash_command="python -m avis.gate")
    compter >> preparer >> entrainer >> juger
