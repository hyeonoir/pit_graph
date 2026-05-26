from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.duckdb import DEFAULT_DB_PATH
from pipelines.dq_checks import run_dq_checks
from pipelines.feature_builder import build_related_stock_features
from scripts.seed_demo_data import RUN_ID, seed_database


def main() -> None:
    parser = argparse.ArgumentParser(description="Run local PIT demo pipeline tasks.")
    parser.add_argument("--seed", action="store_true", help="Reset and seed the local DuckDB demo database.")
    parser.add_argument("--as-of-ts", default="2024-12-31 22:00:00", help="As-of timestamp for feature rebuild.")
    args = parser.parse_args()

    if args.seed:
        seed_database(DEFAULT_DB_PATH)
        print(f"Seeded {DEFAULT_DB_PATH}")
        return

    build_related_stock_features(DEFAULT_DB_PATH, args.as_of_ts, RUN_ID)
    checks = run_dq_checks(DEFAULT_DB_PATH, RUN_ID)
    failed = [check for check in checks if check["status"] != "PASS"]
    if failed:
        raise SystemExit(f"DQ failed: {[check['check_name'] for check in failed]}")
    print(f"Rebuilt PIT features and DQ checks for {args.as_of_ts}")


if __name__ == "__main__":
    main()
