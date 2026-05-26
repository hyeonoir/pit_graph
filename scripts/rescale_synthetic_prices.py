from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.duckdb import DEFAULT_DB_PATH, connect


def main() -> None:
    with connect(DEFAULT_DB_PATH) as con:
        tickers = [row[0] for row in con.execute("SELECT ticker FROM companies WHERE ticker IS NOT NULL ORDER BY ticker").fetchall()]
        adjusted = []
        for ticker in tickers:
            eodhd_first = con.execute(
                """
                SELECT date, adjusted_close
                FROM prices_eod
                WHERE ticker = ? AND source = 'eodhd'
                ORDER BY date
                LIMIT 1
                """,
                [ticker],
            ).fetchone()
            if not eodhd_first:
                continue
            synthetic_prev = con.execute(
                """
                SELECT date, adjusted_close
                FROM prices_eod
                WHERE ticker = ? AND source = 'synthetic_seed_eod' AND date < ?
                ORDER BY date DESC
                LIMIT 1
                """,
                [ticker, eodhd_first[0]],
            ).fetchone()
            if not synthetic_prev or not synthetic_prev[1]:
                continue
            scale = float(eodhd_first[1]) / float(synthetic_prev[1])
            con.execute(
                """
                UPDATE prices_eod
                SET open = open * ?,
                    high = high * ?,
                    low = low * ?,
                    close = close * ?,
                    adjusted_close = adjusted_close * ?
                WHERE ticker = ? AND source = 'synthetic_seed_eod'
                """,
                [scale, scale, scale, scale, scale, ticker],
            )
            adjusted.append((ticker, synthetic_prev[0], synthetic_prev[1], eodhd_first[0], eodhd_first[1], scale))
    for row in adjusted:
        print(f"{row[0]} scaled synthetic prices by {row[5]:.6f} using {row[1]} -> {row[3]}")


if __name__ == "__main__":
    main()
