from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from db.duckdb import connect


def _count(con, query: str, params: list | None = None) -> int:
    return int(con.execute(query, params or []).fetchone()[0])


def run_dq_checks(db_path: str | Path, run_id: str) -> list[dict]:
    created_at = datetime.now(timezone.utc).replace(tzinfo=None)
    checks = [
        (
            "no_future_article_used",
            "critical",
            """
            SELECT COUNT(*)
            FROM feature_lineage l
            JOIN related_stock_features f ON l.feature_id = f.feature_id
            WHERE f.run_id = ? AND l.input_type = 'article' AND l.input_known_at > f.as_of_ts
            """,
        ),
        (
            "no_future_event_used",
            "critical",
            """
            SELECT COUNT(*)
            FROM feature_lineage l
            JOIN related_stock_features f ON l.feature_id = f.feature_id
            WHERE f.run_id = ? AND l.input_type = 'event' AND l.input_known_at > f.as_of_ts
            """,
        ),
        (
            "no_future_kg_edge_used",
            "critical",
            """
            SELECT COUNT(*)
            FROM feature_lineage l
            JOIN related_stock_features f ON l.feature_id = f.feature_id
            WHERE f.run_id = ? AND l.input_type = 'kg_edge' AND l.input_known_at > f.as_of_ts
            """,
        ),
        (
            "no_future_price_used",
            "critical",
            """
            SELECT COUNT(*)
            FROM feature_lineage l
            JOIN related_stock_features f ON l.feature_id = f.feature_id
            WHERE f.run_id = ? AND l.input_type = 'price' AND l.input_known_at > f.as_of_ts
            """,
        ),
        (
            "adjusted_close_not_null",
            "critical",
            "SELECT COUNT(*) FROM prices_eod WHERE adjusted_close IS NULL",
        ),
        (
            "no_duplicate_article_id",
            "major",
            "SELECT COUNT(*) FROM (SELECT article_id FROM news_articles GROUP BY article_id HAVING COUNT(*) > 1)",
        ),
        (
            "no_duplicate_company_ticker",
            "major",
            "SELECT COUNT(*) FROM (SELECT ticker FROM companies WHERE ticker IS NOT NULL GROUP BY ticker HAVING COUNT(*) > 1)",
        ),
        (
            "no_duplicate_kg_edge_fact",
            "major",
            """
            SELECT COUNT(*)
            FROM (
                SELECT subject_id, relation, object_id, event_id, source_article_id
                FROM kg_edges
                GROUP BY subject_id, relation, object_id, event_id, source_article_id
                HAVING COUNT(*) > 1
            )
            """,
        ),
        (
            "recommendations_have_explanation_json",
            "critical",
            "SELECT COUNT(*) FROM related_stock_features WHERE run_id = ? AND (explanation_json IS NULL OR length(explanation_json) = 0)",
        ),
        (
            "recommendations_have_lineage",
            "critical",
            """
            SELECT COUNT(*)
            FROM related_stock_features f
            LEFT JOIN feature_lineage l ON f.feature_id = l.feature_id
            WHERE f.run_id = ?
            GROUP BY f.feature_id
            HAVING COUNT(l.input_id) = 0
            """,
        ),
        (
            "feature_lineage_known_at_lte_as_of",
            "critical",
            """
            SELECT COUNT(*)
            FROM feature_lineage l
            JOIN related_stock_features f ON l.feature_id = f.feature_id
            WHERE f.run_id = ? AND l.input_known_at > f.as_of_ts
            """,
        ),
        (
            "kg_edges_have_evidence_or_article",
            "major",
            "SELECT COUNT(*) FROM kg_edges WHERE (evidence_text IS NULL OR length(evidence_text) = 0) AND source_article_id IS NULL",
        ),
        (
            "events_have_source_article_id",
            "major",
            "SELECT COUNT(*) FROM events WHERE source_article_id IS NULL OR length(source_article_id) = 0",
        ),
        (
            "aliases_map_to_existing_canonical_id",
            "major",
            """
            SELECT COUNT(*)
            FROM entity_aliases a
            LEFT JOIN companies c ON a.canonical_id = c.canonical_id
            WHERE c.canonical_id IS NULL
            """,
        ),
    ]

    with connect(db_path) as con:
        con.execute("DELETE FROM dq_checks WHERE run_id = ?", [run_id])
        results = []
        for name, severity, query in checks:
            params = [run_id] if "?" in query else []
            failed_count = _count(con, f"SELECT COALESCE(SUM(count_value), 0) FROM ({query}) q(count_value)", params)
            status = "PASS" if failed_count == 0 else "FAIL"
            details = {"failed_count": failed_count, "query_scope": "run_id" if params else "global"}
            check_id = f"{run_id}:{name}"
            con.execute(
                """
                INSERT INTO dq_checks
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [check_id, run_id, name, status, severity, failed_count, json.dumps(details), created_at],
            )
            results.append(
                {
                    "check_id": check_id,
                    "run_id": run_id,
                    "check_name": name,
                    "status": status,
                    "severity": severity,
                    "failed_count": failed_count,
                    "details_json": details,
                    "created_at": created_at,
                }
            )
    return results
