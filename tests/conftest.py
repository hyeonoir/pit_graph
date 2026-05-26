from __future__ import annotations

import os

import pytest

from scripts.seed_demo_data import seed_database


@pytest.fixture(scope="session", autouse=True)
def seeded_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("duckdb") / "demo.duckdb"
    os.environ["DEMO_DB_PATH"] = str(path)
    seed_database(path)
    return path
