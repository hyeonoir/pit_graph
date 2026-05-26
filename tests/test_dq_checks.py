from __future__ import annotations

import shutil
from datetime import datetime

from db.duckdb import connect
from pipelines.dq_checks import run_dq_checks


def test_dq_checks_detect_future_leakage(seeded_db, tmp_path):
    db_copy = tmp_path / "leaky.duckdb"
    shutil.copyfile(seeded_db, db_copy)
    with connect(db_copy) as con:
        feature_id = con.execute("SELECT feature_id FROM related_stock_features LIMIT 1").fetchone()[0]
        con.execute(
            "INSERT INTO feature_lineage VALUES (?, ?, ?, ?, ?, ?)",
            [feature_id, "article", "future_article", datetime(2025, 1, 1, 0, 0, 0), "news_cooccurrence_score", 1.0],
        )
    checks = run_dq_checks(db_copy, "seed_demo_2024")
    failures = {check["check_name"]: check for check in checks if check["status"] == "FAIL"}
    assert failures["no_future_article_used"]["failed_count"] >= 1
    assert failures["feature_lineage_known_at_lte_as_of"]["failed_count"] >= 1
