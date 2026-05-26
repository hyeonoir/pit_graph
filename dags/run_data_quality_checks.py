from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from db.duckdb import DEFAULT_DB_PATH
from pipelines.dq_checks import run_dq_checks


def run_data_quality_checks() -> int:
    return len(run_dq_checks(DEFAULT_DB_PATH, "seed_demo_2024"))


with DAG(
    dag_id="run_data_quality_checks",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    tags=["pit-demo", "phase2"],
) as dag:
    PythonOperator(task_id="run_dq_checks", python_callable=run_data_quality_checks)
