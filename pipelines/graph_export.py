from __future__ import annotations

from pathlib import Path

from db.duckdb import connect


def export_kg_json(db_path: str | Path, output_path: str | Path, as_of_ts: str) -> None:
    with connect(db_path) as con:
        rows = con.execute(
            """
            SELECT edge_id, subject_id, subject_type, relation, object_id, object_type,
                   event_id, source_article_id, evidence_text, confidence, known_at
            FROM kg_edges
            WHERE known_at <= ?
              AND (valid_from IS NULL OR valid_from <= ?)
              AND (valid_to IS NULL OR ? < valid_to)
            ORDER BY edge_id
            """,
            [as_of_ts, as_of_ts, as_of_ts],
        ).fetchdf()
    Path(output_path).write_text(rows.to_json(orient="records", date_format="iso", indent=2))
