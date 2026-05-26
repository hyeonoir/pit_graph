from __future__ import annotations

import os
from pathlib import Path

import duckdb


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "demo.duckdb"
SCHEMA_PATH = PROJECT_ROOT / "db" / "schema.sql"


def db_path() -> Path:
    return Path(os.getenv("DEMO_DB_PATH", DEFAULT_DB_PATH)).expanduser()


def connect(path: str | Path | None = None) -> duckdb.DuckDBPyConnection:
    target = Path(path) if path else db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(target))


def initialize_schema(path: str | Path | None = None) -> None:
    with connect(path) as con:
        con.execute(SCHEMA_PATH.read_text())


def rows_as_dicts(con: duckdb.DuckDBPyConnection, query: str, params: list | tuple | None = None) -> list[dict]:
    result = con.execute(query, params or [])
    columns = [desc[0] for desc in result.description]
    return [dict(zip(columns, row, strict=True)) for row in result.fetchall()]
