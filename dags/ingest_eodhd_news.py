from __future__ import annotations

from datetime import date, datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.eodhd_client import EODHDClient


def ingest_eodhd_news() -> int:
    rows = EODHDClient().financial_news("NVDA.US", date(2024, 1, 1), date(2024, 1, 31), limit=25)
    return len(rows)


with DAG(
    dag_id="ingest_eodhd_news",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    tags=["pit-demo", "phase2"],
) as dag:
    PythonOperator(task_id="fetch_financial_news", python_callable=ingest_eodhd_news)
