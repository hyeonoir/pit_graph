from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, time, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.duckdb import DEFAULT_DB_PATH
from pipelines.dq_checks import run_dq_checks
from pipelines.eodhd_ingestion import DEFAULT_UNIVERSE, ingest_eodhd_news, ingest_eodhd_prices, insert_live_pipeline_run
from pipelines.feature_builder import build_related_stock_features
from pipelines.llm_event_pipeline import extract_recent_articles_to_graph


def _parse_date(value: str) -> date:
    return datetime.fromisoformat(value).date()


def _parse_as_of(value: str | None) -> datetime:
    if value:
        return datetime.fromisoformat(value)
    now = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    return now


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest limited live EODHD data and optional GPT event/KG analysis.")
    parser.add_argument("--db-path", default=str(DEFAULT_DB_PATH))
    parser.add_argument("--tickers", nargs="+", default=DEFAULT_UNIVERSE)
    parser.add_argument("--from", dest="from_date", default="2025-01-01")
    parser.add_argument("--to", dest="to_date", default=date.today().isoformat())
    parser.add_argument("--as-of-ts", default=None)
    parser.add_argument("--news-limit-per-ticker", type=int, default=2)
    parser.add_argument("--max-llm-articles", type=int, default=5)
    parser.add_argument("--llm-max-retries", type=int, default=0)
    parser.add_argument("--llm-concurrency", type=int, default=3)
    parser.add_argument("--progress-every", type=int, default=10)
    parser.add_argument("--skip-news", action="store_true")
    parser.add_argument("--skip-llm", action="store_true")
    args = parser.parse_args()

    from_date = _parse_date(args.from_date)
    to_date = _parse_date(args.to_date)
    as_of_ts = _parse_as_of(args.as_of_ts)
    run_id = f"live_{as_of_ts.strftime('%Y%m%d%H%M%S')}"
    started_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    params = {
        "tickers": args.tickers,
        "from": from_date.isoformat(),
        "to": to_date.isoformat(),
        "as_of_ts": as_of_ts.isoformat(sep=" "),
        "news_limit_per_ticker": args.news_limit_per_ticker,
        "max_llm_articles": args.max_llm_articles,
        "llm_max_retries": args.llm_max_retries,
        "llm_concurrency": args.llm_concurrency,
        "progress_every": args.progress_every,
        "skip_news": args.skip_news,
        "skip_llm": args.skip_llm,
    }
    insert_live_pipeline_run(args.db_path, run_id, "RUNNING", started_at, None, params)

    price_count = ingest_eodhd_prices(args.db_path, args.tickers, from_date, to_date)
    news_count = 0
    llm_result = {"articles_considered": 0, "articles_failed": 0, "events_inserted": 0, "edges_inserted": 0}
    if not args.skip_news and args.news_limit_per_ticker > 0:
        news_count = ingest_eodhd_news(args.db_path, args.tickers, from_date, to_date, args.news_limit_per_ticker)
    if not args.skip_llm and args.max_llm_articles > 0:
        llm_result = extract_recent_articles_to_graph(
            args.db_path,
            max_articles=args.max_llm_articles,
            min_published_at=datetime.combine(from_date, time.min),
            max_retries=args.llm_max_retries,
            concurrency=args.llm_concurrency,
            progress_every=args.progress_every,
        )

    feature_count = build_related_stock_features(args.db_path, as_of_ts, run_id)
    checks = run_dq_checks(args.db_path, run_id)
    failed = [check for check in checks if check["status"] != "PASS"]
    status = "SUCCESS" if not failed else "FAILED"
    finished_at = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)
    params.update(
        {
            "prices_inserted": price_count,
            "news_inserted": news_count,
            "llm": llm_result,
            "features_inserted": feature_count,
            "dq_failed_checks": [check["check_name"] for check in failed],
        }
    )
    insert_live_pipeline_run(args.db_path, run_id, status, started_at, finished_at, params)
    if failed:
        raise SystemExit(f"Live ingestion completed with DQ failures: {params['dq_failed_checks']}")
    print(
        "Live ingestion complete: "
        f"prices={price_count}, news={news_count}, "
        f"llm_events={llm_result['events_inserted']}, llm_edges={llm_result['edges_inserted']}, "
        f"features={feature_count}, run_id={run_id}"
    )


if __name__ == "__main__":
    main()
