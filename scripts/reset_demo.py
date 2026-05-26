from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.duckdb import DEFAULT_DB_PATH


def main() -> None:
    for path in [DEFAULT_DB_PATH, DEFAULT_DB_PATH.with_suffix(DEFAULT_DB_PATH.suffix + ".wal")]:
        if path.exists():
            path.unlink()
            print(f"Removed {path}")


if __name__ == "__main__":
    main()
