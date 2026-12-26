"""O1 : récolter les étiquettes, mesurer la dérive, déclencher le réentraînement. Aucun calcul ici."""
import os
from datetime import datetime, timedelta

from airflow.providers.standard.operators.bash import BashOperator
from airflow.providers.standard.operators.python import ShortCircuitOperator
from airflow.providers.standard.operators.trigger_dagrun import TriggerDagRunOperator
from airflow.sdk import DAG


def etiquettes_pretes(dag_run):
    from avis.derive import demande_en_attente

    return demande_en_attente(depuis=dag_run.start_date)


with DAG(
    "surveillance_derive", start_date=datetime(2026, 12, 1), catchup=False, max_active_runs=1,
    schedule=timedelta(minutes=int(os.getenv("PERIODE_SURVEILLANCE_MIN", "5"))),
    default_args={"cwd": "/app"}, tags=["avis"],
):
    recolter = BashOperator(task_id="recolter_etiquettes", bash_command="python -m flux.moderateur")
    mesurer = BashOperator(task_id="mesurer_derive", bash_command="python -m avis.derive")
    pretes = ShortCircuitOperator(task_id="etiquettes_pretes", python_callable=etiquettes_pretes)
    declencher = TriggerDagRunOperator(
        task_id="declencher_reentrainement", trigger_dag_id="reentrainement",
        conf={"origine": "{{ ti.xcom_pull(task_ids='etiquettes_pretes')['origine'] }}",
              "derive_id": "{{ ti.xcom_pull(task_ids='etiquettes_pretes')['derive_id'] }}"})
    recolter >> mesurer >> pretes >> declencher
