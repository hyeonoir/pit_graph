from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from pipelines.llm_extractor import extract_article_events


def extract_financial_events_llm() -> int:
    batch = extract_article_events(
        "airflow_smoke_article",
        "NVIDIA and TSMC discuss AI accelerator supply",
        "NVIDIA and TSMC are mentioned in the context of AI accelerator supply-chain exposure.",
    )
    return len(batch.events) + len(batch.triples)


with DAG(
    dag_id="extract_financial_events_llm",
    start_date=datetime(2024, 1, 1),
    schedule=None,
    catchup=False,
    tags=["pit-demo", "phase2"],
) as dag:
    PythonOperator(task_id="extract_events_and_triples", python_callable=extract_financial_events_llm)
