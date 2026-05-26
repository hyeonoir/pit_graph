from __future__ import annotations

import shutil
from datetime import date

from db.duckdb import connect
from pipelines.eodhd_ingestion import ingest_eodhd_news, ingest_eodhd_prices


class FakeEODHDClient:
    def historical_eod_prices(self, ticker, from_date, to_date):
        return [
            {
                "date": "2025-01-02",
                "open": 100,
                "high": 103,
                "low": 99,
                "close": 102,
                "adjusted_close": 101.5,
                "volume": 12345,
            }
        ]

    def financial_news(self, ticker, from_date, to_date, limit=100):
        return [
            {
                "date": "2025-01-02T14:00:00Z",
                "title": "NVIDIA and TSMC expand AI accelerator supply",
                "content": "NVIDIA and TSMC are mentioned in AI accelerator supply-chain context.",
                "link": "https://example.local/live-news",
                "symbols": ["NVDA.US", "TSM.US"],
                "sentiment": {"polarity": 0.4},
            }
        ][:limit]


def test_eodhd_ingestion_upserts_prices_and_news(seeded_db, tmp_path):
    db_copy = tmp_path / "ingest.duckdb"
    shutil.copyfile(seeded_db, db_copy)
    client = FakeEODHDClient()
    price_count = ingest_eodhd_prices(db_copy, ["NVDA.US"], date(2025, 1, 1), date(2025, 1, 3), client)
    news_count = ingest_eodhd_news(db_copy, ["NVDA.US", "TSM.US"], date(2025, 1, 1), date(2025, 1, 3), 1, client)

    with connect(db_copy) as con:
        price = con.execute(
            "SELECT adjusted_close, known_at FROM prices_eod WHERE ticker = 'NVDA.US' AND date = '2025-01-02' AND source = 'eodhd'"
        ).fetchone()
        articles = con.execute("SELECT COUNT(*) FROM news_articles WHERE source = 'eodhd'").fetchone()[0]
        article_tickers = con.execute(
            "SELECT COUNT(*) FROM article_tickers WHERE article_id IN (SELECT article_id FROM news_articles WHERE source = 'eodhd')"
        ).fetchone()[0]

    assert price_count == 1
    assert news_count == 1
    assert price[0] == 101.5
    assert str(price[1]) == "2025-01-02 21:00:00"
    assert articles == 1
    assert article_tickers == 2
