from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

from db.duckdb import connect
from pipelines.canonicalization import canonicalize
from pipelines.eodhd_client import EODHDClient


DEFAULT_UNIVERSE = [
    "NVDA.US",
    "AMD.US",
    "TSM.US",
    "ASML.US",
    "AVGO.US",
    "MSFT.US",
    "GOOGL.US",
    "AAPL.US",
    "AMZN.US",
    "META.US",
]


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _price_known_at(value: date) -> datetime:
    return datetime.combine(value, time(21, 0, 0))


def _parse_date(value: Any) -> date | None:
    if not value:
        return None
    return datetime.fromisoformat(str(value)[:10]).date()


def _parse_datetime(value: Any, fallback: datetime) -> datetime:
    if not value:
        return fallback
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        try:
            parsed = datetime.strptime(str(value)[:19], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            return fallback
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed


def _float_or_none(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)


def _sentiment_score(value: Any) -> float:
    if isinstance(value, dict):
        for key in ["polarity", "score", "sentiment"]:
            if key in value and value[key] is not None:
                return float(value[key])
        return 0.0
    if value is None or value == "":
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        lowered = str(value).lower()
        if "positive" in lowered:
            return 0.5
        if "negative" in lowered:
            return -0.5
        return 0.0


def _article_id(row: dict[str, Any]) -> str:
    stable = row.get("link") or row.get("url") or f"{row.get('date')}:{row.get('title')}"
    return "eodhd_" + hashlib.sha256(str(stable).encode("utf-8")).hexdigest()[:24]


def _content_hash(title: str, content: str) -> str:
    return hashlib.sha256(f"{title}\n{content}".encode("utf-8")).hexdigest()


def ingest_eodhd_prices(
    db_path: str | Path,
    tickers: list[str],
    from_date: date,
    to_date: date,
    client: EODHDClient | None = None,
) -> int:
    client = client or EODHDClient()
    rows: list[tuple] = []
    ingest_started_at = _utc_now_naive()
    for ticker in tickers:
        for item in client.historical_eod_prices(ticker, from_date, to_date):
            price_date = _parse_date(item.get("date"))
            if price_date is None:
                continue
            adjusted_close = _float_or_none(item.get("adjusted_close") or item.get("adjustedClose") or item.get("adjusted_close_price"))
            close = _float_or_none(item.get("close"))
            if adjusted_close is None:
                adjusted_close = close
            if adjusted_close is None:
                continue
            known_at = _price_known_at(price_date)
            rows.append(
                (
                    ticker,
                    price_date,
                    _float_or_none(item.get("open")),
                    _float_or_none(item.get("high")),
                    _float_or_none(item.get("low")),
                    close,
                    adjusted_close,
                    int(item.get("volume") or 0),
                    "eodhd",
                    known_at,
                    known_at,
                    ingest_started_at,
                )
            )

    with connect(db_path) as con:
        for row in rows:
            con.execute(
                "DELETE FROM prices_eod WHERE ticker = ? AND date = ? AND source = ?",
                [row[0], row[1], row[8]],
            )
        if rows:
            con.executemany("INSERT INTO prices_eod VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return len(rows)


def ingest_eodhd_news(
    db_path: str | Path,
    tickers: list[str],
    from_date: date,
    to_date: date,
    limit_per_ticker: int = 2,
    client: EODHDClient | None = None,
) -> int:
    client = client or EODHDClient()
    articles_by_id: dict[str, tuple] = {}
    tickers_by_article: dict[str, set[str]] = {}
    ingested_at = _utc_now_naive()

    for ticker in tickers:
        for item in client.financial_news(ticker, from_date, to_date, limit=limit_per_ticker):
            title = str(item.get("title") or "").strip()
            content = str(item.get("content") or item.get("text") or item.get("description") or "").strip()
            if not title:
                continue
            published_at = _parse_datetime(item.get("date") or item.get("published_at") or item.get("publishedAt"), ingested_at)
            known_at = max(published_at, ingested_at)
            article_id = _article_id(item)
            symbols = item.get("symbols") or item.get("tickers") or item.get("ticker") or [ticker]
            if isinstance(symbols, str):
                symbols = [part.strip() for part in symbols.replace(",", " ").split() if part.strip()]
            mapped_tickers = {canonicalize(symbol) for symbol in symbols}
            mapped_tickers.add(ticker)
            valid_tickers = {value for value in mapped_tickers if value in tickers}
            if not valid_tickers:
                continue
            articles_by_id[article_id] = (
                article_id,
                title,
                content or title,
                published_at,
                known_at,
                item.get("link") or item.get("url") or "",
                "eodhd",
                _content_hash(title, content or title),
                _sentiment_score(item.get("sentiment")),
                ingested_at,
            )
            tickers_by_article.setdefault(article_id, set()).update(valid_tickers)

    with connect(db_path) as con:
        for article_id in articles_by_id:
            con.execute("DELETE FROM article_tickers WHERE article_id = ?", [article_id])
            con.execute("DELETE FROM news_articles WHERE article_id = ?", [article_id])
        if articles_by_id:
            con.executemany("INSERT INTO news_articles VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", list(articles_by_id.values()))
            con.executemany(
                "INSERT INTO article_tickers VALUES (?, ?)",
                [(article_id, ticker) for article_id, ticker_set in tickers_by_article.items() for ticker in sorted(ticker_set)],
            )
    return len(articles_by_id)


def insert_live_pipeline_run(
    db_path: str | Path,
    run_id: str,
    status: str,
    started_at: datetime,
    finished_at: datetime | None,
    params: dict[str, Any],
) -> None:
    with connect(db_path) as con:
        con.execute("DELETE FROM pipeline_runs WHERE run_id = ?", [run_id])
        con.execute(
            "INSERT INTO pipeline_runs VALUES (?, ?, ?, ?, ?, ?)",
            [run_id, "live_eodhd_openai_pipeline", status, started_at, finished_at, json.dumps(params)],
        )
