from __future__ import annotations

from datetime import date, datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.eodhd_client import EODHDClient


def ingest_eodhd_market_data() -> int:
    rows = EODHDClient().historical_eod_prices("NVDA.US", date(2024, 1, 1), date(2024, 1, 31))
    return len(rows)


with DAG(
    dag_id="ingest_eodhd_market_data",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    tags=["pit-demo", "phase2"],
) as dag:
    PythonOperator(task_id="fetch_historical_eod_prices", python_callable=ingest_eodhd_market_data)
