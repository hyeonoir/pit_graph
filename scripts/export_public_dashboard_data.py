from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.duckdb import DEFAULT_DB_PATH, connect, rows_as_dicts


DEFAULT_OUTPUT = PROJECT_ROOT / "frontend" / "public" / "data" / "dashboard.json"


def _json_default(value: Any) -> str:
    if isinstance(value, datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, date):
        return value.isoformat()
    return str(value)


def export_public_dashboard_data(db_path: str | Path = DEFAULT_DB_PATH, output_path: str | Path = DEFAULT_OUTPUT) -> Path:
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    with connect(db_path) as con:
        payload = {
            "generated_at": datetime.utcnow().isoformat(sep=" "),
            "tickers": rows_as_dicts(
                con,
                """
                SELECT canonical_id, ticker, name, exchange, sector, industry, country
                FROM companies
                WHERE is_public = true AND ticker IS NOT NULL
                ORDER BY ticker
                """,
            ),
            "as_of_dates": [
                row[0].isoformat(sep=" ")
                for row in con.execute(
                    "SELECT DISTINCT as_of_ts FROM related_stock_features ORDER BY as_of_ts"
                ).fetchall()
            ],
            "prices": rows_as_dicts(
                con,
                """
                SELECT ticker, date, adjusted_close AS price, adjusted_close, volume, known_at
                FROM prices_eod
                ORDER BY ticker, date, source
                """,
            ),
            "news": rows_as_dicts(
                con,
                """
                SELECT article_id, title, content, published_at, known_at,
                       source_url, source, sentiment_score
                FROM news_articles
                ORDER BY known_at DESC
                """,
            ),
            "article_tickers": rows_as_dicts(con, "SELECT article_id, ticker FROM article_tickers"),
            "events": rows_as_dicts(
                con,
                """
                SELECT event_id, event_type, event_date, announced_at, published_at,
                       known_at, summary, confidence, source_article_id
                FROM events
                ORDER BY known_at DESC
                """,
            ),
            "event_entities": rows_as_dicts(con, "SELECT event_id, canonical_id, entity_role FROM event_entities"),
            "kg_edges": rows_as_dicts(
                con,
                """
                SELECT edge_id, subject_id, subject_type, relation, object_id, object_type,
                       event_id, source_article_id, evidence_text, confidence, event_date,
                       published_at, known_at, valid_from, valid_to
                FROM kg_edges
                ORDER BY known_at, edge_id
                """,
            ),
            "related_stock_features": rows_as_dicts(
                con,
                """
                SELECT feature_id, run_id, as_of_ts, target_ticker, related_ticker,
                       corr_20d, corr_60d, rolling_corr_score, news_cooccurrence_score,
                       event_coexposure_score, graph_proximity_score, combined_score,
                       explanation, explanation_json, created_at
                FROM related_stock_features
                ORDER BY as_of_ts, target_ticker, combined_score DESC
                """,
            ),
            "feature_lineage": rows_as_dicts(
                con,
                """
                SELECT feature_id, input_type, input_id, input_known_at,
                       contribution_name, contribution_value
                FROM feature_lineage
                WHERE feature_id IN (
                    SELECT feature_id FROM related_stock_features
                    WHERE as_of_ts IN (
                        SELECT as_of_ts
                        FROM related_stock_features
                        GROUP BY as_of_ts
                        ORDER BY as_of_ts DESC
                        LIMIT 3
                    )
                )
                ORDER BY feature_id, input_type, input_known_at DESC
                """,
            ),
            "dq_checks": rows_as_dicts(
                con,
                """
                SELECT check_id, run_id, check_name, status, severity, failed_count, details_json, created_at
                FROM dq_checks
                ORDER BY created_at DESC, check_name
                """,
            ),
            "pipeline_runs": rows_as_dicts(
                con,
                """
                SELECT run_id, pipeline_name, status, started_at, finished_at, params_json
                FROM pipeline_runs
                ORDER BY started_at DESC
                """,
            ),
        }
    output.write_text(json.dumps(payload, default=_json_default, ensure_ascii=False))
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="Export public dashboard JSON for static hosting.")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()
    output = export_public_dashboard_data(args.db_path, args.output)
    print(f"Exported public dashboard data to {output}")


if __name__ == "__main__":
    main()
