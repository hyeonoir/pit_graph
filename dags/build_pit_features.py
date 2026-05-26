from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from db.duckdb import DEFAULT_DB_PATH
from pipelines.feature_builder import build_related_stock_features


def build_pit_features() -> int:
    return build_related_stock_features(DEFAULT_DB_PATH, "2024-12-31 22:00:00", "airflow_feature_build")


with DAG(
    dag_id="build_pit_features",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    tags=["pit-demo", "phase2"],
) as dag:
    PythonOperator(task_id="build_related_stock_features", python_callable=build_pit_features)
