from __future__ import annotations

import json
import math
from collections import defaultdict, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from db.duckdb import connect


FEATURE_WEIGHTS = {
    "rolling_corr_score": 0.35,
    "news_cooccurrence_score": 0.20,
    "event_coexposure_score": 0.25,
    "graph_proximity_score": 0.20,
}


def _json_default(value: Any) -> str:
    if isinstance(value, (datetime, pd.Timestamp)):
        return value.isoformat()
    return str(value)


def _to_ts(value: str | datetime | pd.Timestamp) -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return ts


def _decay(as_of_ts: pd.Timestamp, known_at: Any, half_life_days: float) -> float:
    age_days = max((as_of_ts - _to_ts(known_at)).days, 0)
    return math.exp(-age_days / half_life_days)


def _score_from_raw(value: float, scale: float = 1.0) -> float:
    return float(1.0 - math.exp(-max(value, 0.0) / scale))


def _path_between(edges: pd.DataFrame, source: str, target: str, max_depth: int = 3) -> list[dict]:
    graph: dict[str, list[dict]] = defaultdict(list)
    for edge in edges.to_dict("records"):
        graph[edge["subject_id"]].append({**edge, "from": edge["subject_id"], "to": edge["object_id"]})
        graph[edge["object_id"]].append({**edge, "from": edge["object_id"], "to": edge["subject_id"]})

    queue = deque([(source, [])])
    seen = {source}
    while queue:
        node, path = queue.popleft()
        if len(path) >= max_depth:
            continue
        for edge in graph.get(node, []):
            if edge["to"] in seen:
                continue
            next_path = path + [edge]
            if edge["to"] == target:
                return next_path
            seen.add(edge["to"])
            queue.append((edge["to"], next_path))
    return []


def build_related_stock_features(
    db_path: str | Path,
    as_of_ts: str | datetime,
    run_id: str,
) -> int:
    as_of = _to_ts(as_of_ts)
    created_at = datetime.now(timezone.utc).replace(tzinfo=None)

    with connect(db_path) as con:
        companies = con.execute(
            """
            SELECT canonical_id, ticker, name
            FROM companies
            WHERE is_public = true AND ticker IS NOT NULL
            ORDER BY ticker
            """
        ).fetchdf()
        tickers = companies["ticker"].tolist()
        name_by_ticker = dict(zip(companies["ticker"], companies["name"], strict=True))

        prices = con.execute(
            """
            SELECT ticker, date, adjusted_close, known_at, source
            FROM prices_eod
            WHERE known_at <= ?
            ORDER BY ticker, date
            """,
            [as_of.to_pydatetime()],
        ).fetchdf()

        article_rows = con.execute(
            """
            SELECT a.article_id, a.title, a.known_at, a.sentiment_score, article_ticker.ticker
            FROM news_articles a
            JOIN article_tickers article_ticker ON a.article_id = article_ticker.article_id
            WHERE a.known_at <= ?
            """,
            [as_of.to_pydatetime()],
        ).fetchdf()

        events = con.execute(
            """
            SELECT event_id, event_type, event_date, known_at, summary, confidence, source_article_id
            FROM events
            WHERE known_at <= ?
            """,
            [as_of.to_pydatetime()],
        ).fetchdf()

        event_entities = con.execute(
            """
            SELECT ee.event_id, c.ticker, ee.canonical_id, ee.entity_role
            FROM event_entities ee
            LEFT JOIN companies c ON ee.canonical_id = c.canonical_id
            WHERE ee.event_id IN (SELECT event_id FROM events WHERE known_at <= ?)
            """,
            [as_of.to_pydatetime()],
        ).fetchdf()

        edges = con.execute(
            """
            SELECT *
            FROM kg_edges
            WHERE known_at <= ?
              AND (valid_from IS NULL OR valid_from <= ?)
              AND (valid_to IS NULL OR ? < valid_to)
            """,
            [as_of.to_pydatetime(), as_of.to_pydatetime(), as_of.to_pydatetime()],
        ).fetchdf()

        con.execute(
            "DELETE FROM feature_lineage WHERE feature_id IN (SELECT feature_id FROM related_stock_features WHERE run_id = ? AND as_of_ts = ?)",
            [run_id, as_of.to_pydatetime()],
        )
        con.execute("DELETE FROM related_stock_features WHERE run_id = ? AND as_of_ts = ?", [run_id, as_of.to_pydatetime()])

        price_returns: dict[str, pd.DataFrame] = {}
        price_rows_by_ticker: dict[str, pd.DataFrame] = {}
        for ticker in tickers:
            ticker_prices = prices[prices["ticker"] == ticker].copy()
            ticker_prices = ticker_prices.sort_values("date")
            ticker_prices["log_return"] = np.log(ticker_prices["adjusted_close"]).diff()
            price_rows_by_ticker[ticker] = ticker_prices
            price_returns[ticker] = ticker_prices[["date", "log_return"]].dropna()

        article_tickers = article_rows.groupby("article_id")["ticker"].apply(set).to_dict() if not article_rows.empty else {}
        events_by_id = events.set_index("event_id").to_dict("index") if not events.empty else {}
        event_tickers = event_entities.dropna(subset=["ticker"]).groupby("event_id")["ticker"].apply(set).to_dict() if not event_entities.empty else {}

        features: list[dict] = []
        lineage: list[tuple] = []

        for target in tickers:
            target_raw: list[dict] = []
            for related in tickers:
                if related == target:
                    continue

                merged_returns = price_returns[target].merge(
                    price_returns[related],
                    on="date",
                    suffixes=("_target", "_related"),
                ).sort_values("date")
                corr_20d = merged_returns.tail(20)["log_return_target"].corr(merged_returns.tail(20)["log_return_related"])
                corr_60d = merged_returns.tail(60)["log_return_target"].corr(merged_returns.tail(60)["log_return_related"])
                corr_20d = 0.0 if pd.isna(corr_20d) else float(corr_20d)
                corr_60d = 0.0 if pd.isna(corr_60d) else float(corr_60d)
                corr_20_score = (max(min(corr_20d, 1.0), -1.0) + 1.0) / 2.0
                corr_60_score = (max(min(corr_60d, 1.0), -1.0) + 1.0) / 2.0
                rolling_corr_score = 0.4 * corr_20_score + 0.6 * corr_60_score

                co_articles = []
                news_raw = 0.0
                for article_id, mentioned in article_tickers.items():
                    if target in mentioned and related in mentioned:
                        row = article_rows[article_rows["article_id"] == article_id].iloc[0]
                        weight = _decay(as_of, row["known_at"], 120.0) * (0.75 + abs(float(row["sentiment_score"] or 0.0)))
                        news_raw += weight
                        co_articles.append(
                            {
                                "article_id": article_id,
                                "title": row["title"],
                                "known_at": row["known_at"],
                                "weight": weight,
                            }
                        )
                news_cooccurrence_score = _score_from_raw(news_raw, scale=100.0)

                co_events = []
                event_raw = 0.0
                for event_id, mentioned in event_tickers.items():
                    if target in mentioned and related in mentioned and event_id in events_by_id:
                        event = events_by_id[event_id]
                        weight = float(event["confidence"] or 0.0) * _decay(as_of, event["known_at"], 180.0)
                        if event["event_type"] in {"supply_chain", "export_control", "cloud_ai_infra", "capex"}:
                            weight *= 1.2
                        event_raw += weight
                        co_events.append(
                            {
                                "event_id": event_id,
                                "event_type": event["event_type"],
                                "summary": event["summary"],
                                "known_at": event["known_at"],
                                "confidence": event["confidence"],
                                "weight": weight,
                            }
                        )

                target_themes = set(edges[(edges["subject_id"] == target) & (edges["relation"].isin(["EXPOSED_TO_THEME", "USES_TECHNOLOGY"]))]["object_id"])
                related_themes = set(edges[(edges["subject_id"] == related) & (edges["relation"].isin(["EXPOSED_TO_THEME", "USES_TECHNOLOGY"]))]["object_id"])
                shared_theme_bonus = 0.15 * len(target_themes.intersection(related_themes))
                event_coexposure_score = _score_from_raw(event_raw + shared_theme_bonus)

                path = _path_between(edges, target, related, max_depth=3)
                if path:
                    avg_confidence = sum(float(edge["confidence"] or 0.0) for edge in path) / len(path)
                    graph_proximity_score = max(0.0, (1.0 - 0.18 * (len(path) - 1)) * avg_confidence)
                else:
                    graph_proximity_score = 0.0

                raw_score = (
                    FEATURE_WEIGHTS["rolling_corr_score"] * rolling_corr_score
                    + FEATURE_WEIGHTS["news_cooccurrence_score"] * news_cooccurrence_score
                    + FEATURE_WEIGHTS["event_coexposure_score"] * event_coexposure_score
                    + FEATURE_WEIGHTS["graph_proximity_score"] * graph_proximity_score
                )

                target_raw.append(
                    {
                        "target_ticker": target,
                        "related_ticker": related,
                        "corr_20d": corr_20d,
                        "corr_60d": corr_60d,
                        "rolling_corr_score": rolling_corr_score,
                        "news_cooccurrence_score": news_cooccurrence_score,
                        "event_coexposure_score": event_coexposure_score,
                        "graph_proximity_score": graph_proximity_score,
                        "raw_score": raw_score,
                        "articles": sorted(co_articles, key=lambda item: item["weight"], reverse=True)[:3],
                        "events": sorted(co_events, key=lambda item: item["weight"], reverse=True)[:3],
                        "path": path,
                    }
                )

            scores = [row["raw_score"] for row in target_raw]
            min_score, max_score = min(scores), max(scores)
            for row in target_raw:
                if max_score > min_score:
                    combined_score = 100.0 * (row["raw_score"] - min_score) / (max_score - min_score)
                else:
                    combined_score = 100.0 * row["raw_score"]

                feature_id = f"{run_id}:{as_of.strftime('%Y%m%d%H%M%S')}:{row['target_ticker']}:{row['related_ticker']}"
                top_path = [
                    {
                        "edge_id": edge["edge_id"],
                        "traversal_from": edge["from"],
                        "traversal_to": edge["to"],
                        "subject_id": edge["subject_id"],
                        "relation": edge["relation"],
                        "object_id": edge["object_id"],
                        "evidence_text": edge["evidence_text"],
                        "known_at": edge["known_at"],
                        "event_id": edge["event_id"],
                        "source_article_id": edge["source_article_id"],
                    }
                    for edge in row["path"]
                ]
                contribution_breakdown = {
                    "rolling_corr_score": row["rolling_corr_score"],
                    "news_cooccurrence_score": row["news_cooccurrence_score"],
                    "event_coexposure_score": row["event_coexposure_score"],
                    "graph_proximity_score": row["graph_proximity_score"],
                    "weights": FEATURE_WEIGHTS,
                }
                strongest_reason = "return co-movement"
                if row["path"]:
                    strongest_reason = f"graph path via {row['path'][0]['relation']}"
                if row["events"]:
                    strongest_reason = row["events"][0]["event_type"].replace("_", " ")
                explanation = (
                    f"Recommended because {row['target_ticker']} and {row['related_ticker']} share {strongest_reason}, "
                    f"with PIT-safe evidence known by {as_of.strftime('%Y-%m-%d %H:%M:%S')}."
                )
                source_known_at = []
                source_known_at.extend(item["known_at"] for item in row["articles"])
                source_known_at.extend(item["known_at"] for item in row["events"])
                source_known_at.extend(edge["known_at"] for edge in row["path"])
                explanation_json = {
                    "sentence": explanation,
                    "contributions": contribution_breakdown,
                    "top_event_evidence": row["events"],
                    "top_kg_path": top_path,
                    "input_article_ids": [item["article_id"] for item in row["articles"]],
                    "input_event_ids": [item["event_id"] for item in row["events"]],
                    "source_known_at": source_known_at,
                    "target_name": name_by_ticker.get(row["target_ticker"], row["target_ticker"]),
                    "related_name": name_by_ticker.get(row["related_ticker"], row["related_ticker"]),
                }

                features.append(
                    {
                        "feature_id": feature_id,
                        "run_id": run_id,
                        "as_of_ts": as_of.to_pydatetime(),
                        "target_ticker": row["target_ticker"],
                        "related_ticker": row["related_ticker"],
                        "corr_20d": row["corr_20d"],
                        "corr_60d": row["corr_60d"],
                        "rolling_corr_score": row["rolling_corr_score"],
                        "news_cooccurrence_score": row["news_cooccurrence_score"],
                        "event_coexposure_score": row["event_coexposure_score"],
                        "graph_proximity_score": row["graph_proximity_score"],
                        "combined_score": combined_score,
                        "explanation": explanation,
                        "explanation_json": json.dumps(explanation_json, default=_json_default),
                        "created_at": created_at,
                    }
                )

                for ticker in [row["target_ticker"], row["related_ticker"]]:
                    for _, price_row in price_rows_by_ticker[ticker].tail(60).iterrows():
                        lineage.append(
                            (
                                feature_id,
                                "price",
                                f"{ticker}:{price_row['date']}:seed_eod",
                                price_row["known_at"],
                                "rolling_corr_score",
                                row["rolling_corr_score"],
                            )
                        )
                for item in row["articles"]:
                    lineage.append((feature_id, "article", item["article_id"], item["known_at"], "news_cooccurrence_score", row["news_cooccurrence_score"]))
                for item in row["events"]:
                    lineage.append((feature_id, "event", item["event_id"], item["known_at"], "event_coexposure_score", row["event_coexposure_score"]))
                for edge in row["path"]:
                    lineage.append((feature_id, "kg_edge", edge["edge_id"], edge["known_at"], "graph_proximity_score", row["graph_proximity_score"]))

        if features:
            con.executemany(
                """
                INSERT INTO related_stock_features
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        item["feature_id"],
                        item["run_id"],
                        item["as_of_ts"],
                        item["target_ticker"],
                        item["related_ticker"],
                        item["corr_20d"],
                        item["corr_60d"],
                        item["rolling_corr_score"],
                        item["news_cooccurrence_score"],
                        item["event_coexposure_score"],
                        item["graph_proximity_score"],
                        item["combined_score"],
                        item["explanation"],
                        item["explanation_json"],
                        item["created_at"],
                    )
                    for item in features
                ],
            )
        if lineage:
            con.executemany(
                """
                INSERT INTO feature_lineage
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                lineage,
            )
    return len(features)
