from __future__ import annotations

import json
from collections import defaultdict, deque
from datetime import datetime
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from db.duckdb import connect, db_path, rows_as_dicts


app = FastAPI(title="PIT-Aware AI Semiconductor Event Graph API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _parse_ts(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


def _effective_as_of(con, as_of_ts: str | None) -> datetime:
    parsed = _parse_ts(as_of_ts)
    if parsed:
        return parsed
    row = con.execute("SELECT MAX(as_of_ts) FROM related_stock_features").fetchone()
    if not row or row[0] is None:
        raise HTTPException(status_code=404, detail="No as-of timestamps found. Run make seed first.")
    return row[0]


def _latest_feature_as_of(con, ticker: str, as_of: datetime) -> datetime | None:
    return con.execute(
        """
        SELECT MAX(as_of_ts)
        FROM related_stock_features
        WHERE target_ticker = ? AND as_of_ts <= ?
        """,
        [ticker, as_of],
    ).fetchone()[0]


@app.get("/health")
def health() -> dict:
    path = db_path()
    return {"status": "ok", "database": str(path), "database_exists": path.exists()}


@app.get("/tickers")
def tickers() -> list[dict]:
    with connect() as con:
        return rows_as_dicts(
            con,
            """
            SELECT canonical_id, ticker, name, exchange, sector, industry, country
            FROM companies
            WHERE is_public = true AND ticker IS NOT NULL
            ORDER BY ticker
            """,
        )


@app.get("/as-of-dates")
def as_of_dates(ticker: str | None = None) -> list[str]:
    with connect() as con:
        if ticker:
            rows = con.execute(
                """
                SELECT DISTINCT as_of_ts AS ts
                FROM related_stock_features
                WHERE target_ticker = ?
                UNION
                SELECT DISTINCT a.known_at AS ts
                FROM news_articles a
                JOIN article_tickers art ON a.article_id = art.article_id
                WHERE art.ticker = ?
                UNION
                SELECT DISTINCT e.known_at AS ts
                FROM events e
                JOIN event_entities ee ON e.event_id = ee.event_id
                WHERE ee.canonical_id = ?
                ORDER BY ts
                """,
                [ticker, ticker, ticker],
            ).fetchall()
            return [row[0].isoformat(sep=" ") for row in rows]
        rows = con.execute(
            "SELECT DISTINCT as_of_ts FROM related_stock_features ORDER BY as_of_ts"
        ).fetchall()
    return [row[0].isoformat(sep=" ") for row in rows]


@app.get("/prices/{ticker}")
def prices(
    ticker: str,
    from_date: Annotated[str | None, Query(alias="from")] = None,
    to_date: Annotated[str | None, Query(alias="to")] = None,
    as_of_ts: str | None = None,
) -> list[dict]:
    with connect() as con:
        as_of = _effective_as_of(con, as_of_ts)
        params: list = [ticker, as_of]
        filters = ["ticker = ?", "known_at <= ?"]
        if from_date:
            filters.append("date >= ?")
            params.append(from_date)
        if to_date:
            filters.append("date <= ?")
            params.append(to_date)
        return rows_as_dicts(
            con,
            f"""
            SELECT ticker, date, adjusted_close AS price, adjusted_close, volume, known_at
            FROM prices_eod
            WHERE {' AND '.join(filters)}
            ORDER BY date
            """,
            params,
        )


@app.get("/news")
def news(
    ticker: str | None = None,
    from_date: Annotated[str | None, Query(alias="from")] = None,
    to_date: Annotated[str | None, Query(alias="to")] = None,
    as_of_ts: str | None = None,
) -> list[dict]:
    with connect() as con:
        as_of = _effective_as_of(con, as_of_ts)
        params: list = [as_of]
        filters = ["a.known_at <= ?"]
        if ticker:
            filters.append("article_ticker.ticker = ?")
            params.append(ticker)
        if from_date:
            filters.append("CAST(a.published_at AS DATE) >= ?")
            params.append(from_date)
        if to_date:
            filters.append("CAST(a.published_at AS DATE) <= ?")
            params.append(to_date)
        return rows_as_dicts(
            con,
            f"""
            SELECT DISTINCT a.article_id, a.title, a.content, a.published_at, a.known_at,
                   a.source_url, a.source, a.sentiment_score
            FROM news_articles a
            JOIN article_tickers article_ticker ON a.article_id = article_ticker.article_id
            WHERE {' AND '.join(filters)}
            ORDER BY a.known_at DESC
            """,
            params,
        )


@app.get("/events")
def events(ticker: str | None = None, as_of_ts: str | None = None) -> list[dict]:
    with connect() as con:
        as_of = _effective_as_of(con, as_of_ts)
        params: list = [as_of]
        filters = ["e.known_at <= ?"]
        if ticker:
            filters.append("c.ticker = ?")
            params.append(ticker)
        return rows_as_dicts(
            con,
            f"""
            SELECT DISTINCT e.event_id, e.event_type, e.event_date, e.announced_at,
                   e.published_at, e.known_at, e.summary, e.confidence,
                   e.source_article_id
            FROM events e
            JOIN event_entities ee ON e.event_id = ee.event_id
            LEFT JOIN companies c ON ee.canonical_id = c.canonical_id
            WHERE {' AND '.join(filters)}
            ORDER BY e.known_at DESC
            """,
            params,
        )


@app.get("/related-stocks/{ticker}")
def related_stocks(ticker: str, as_of_ts: str | None = None, limit: int = 5) -> list[dict]:
    with connect() as con:
        as_of = _effective_as_of(con, as_of_ts)
        feature_as_of = _latest_feature_as_of(con, ticker, as_of)
        if feature_as_of is None:
            return []
        rows = rows_as_dicts(
            con,
            """
            SELECT feature_id, run_id, as_of_ts, target_ticker, related_ticker,
                   corr_20d, corr_60d, rolling_corr_score, news_cooccurrence_score,
                   event_coexposure_score, graph_proximity_score, combined_score,
                   explanation, explanation_json, created_at
            FROM related_stock_features
            WHERE target_ticker = ? AND as_of_ts = ?
            ORDER BY combined_score DESC
            LIMIT ?
            """,
            [ticker, feature_as_of, limit],
        )
        for row in rows:
            row["explanation_json"] = json.loads(row["explanation_json"])
        return rows


@app.get("/kg")
def kg(ticker: str | None = None, as_of_ts: str | None = None, depth: int = 2) -> dict:
    with connect() as con:
        as_of = _effective_as_of(con, as_of_ts)
        all_edges = rows_as_dicts(
            con,
            """
            SELECT edge_id, subject_id, subject_type, relation, object_id, object_type,
                   event_id, source_article_id, evidence_text, confidence, event_date,
                   published_at, known_at, valid_from, valid_to
            FROM kg_edges
            WHERE known_at <= ?
              AND (valid_from IS NULL OR valid_from <= ?)
              AND (valid_to IS NULL OR ? < valid_to)
            ORDER BY known_at, edge_id
            """,
            [as_of, as_of, as_of],
        )
        selected_edges = all_edges
        if ticker:
            feature_as_of = _latest_feature_as_of(con, ticker, as_of)
            core_companies = {ticker}
            evidence_edge_ids = set()
            evidence_event_ids = set()
            if feature_as_of:
                feature_rows = rows_as_dicts(
                    con,
                    """
                    SELECT related_ticker, explanation_json
                    FROM related_stock_features
                    WHERE target_ticker = ? AND as_of_ts = ?
                    ORDER BY combined_score DESC
                    LIMIT 4
                    """,
                    [ticker, feature_as_of],
                )
                for feature in feature_rows:
                    core_companies.add(feature["related_ticker"])
                    explanation = json.loads(feature["explanation_json"])
                    for edge in explanation.get("top_kg_path", []):
                        if edge.get("edge_id"):
                            evidence_edge_ids.add(edge["edge_id"])
                    for event in explanation.get("top_event_evidence", []):
                        if event.get("event_id"):
                            evidence_event_ids.add(event["event_id"])

            selected_by_id = {}
            for edge in all_edges:
                connects_core = edge["subject_id"] in core_companies and edge["object_id"] in core_companies
                explains_event = (
                    edge["relation"] == "AFFECTED_BY_EVENT"
                    and edge["subject_id"] in core_companies
                    and (edge["event_id"] in evidence_event_ids or edge["object_id"] in evidence_event_ids)
                )
                explains_theme = (
                    edge["subject_id"] in core_companies
                    and edge["relation"] in {"EXPOSED_TO_THEME", "USES_TECHNOLOGY", "PRODUCES", "SUPPLIES_TO", "CUSTOMER_OF", "COMPETES_WITH", "PARTNERS_WITH"}
                )
                if edge["edge_id"] in evidence_edge_ids or connects_core or explains_event or explains_theme:
                    selected_by_id[edge["edge_id"]] = edge
            selected_edges = sorted(
                selected_by_id.values(),
                key=lambda edge: (
                    0 if edge["edge_id"] in evidence_edge_ids else 1,
                    0 if edge["relation"] != "AFFECTED_BY_EVENT" else 1,
                    -(edge["confidence"] or 0.0),
                    edge["known_at"],
                    edge["edge_id"],
                ),
            )[:24]

            if not selected_edges:
                graph = defaultdict(list)
                for edge in all_edges:
                    graph[edge["subject_id"]].append((edge["object_id"], edge))
                    graph[edge["object_id"]].append((edge["subject_id"], edge))
                seen_nodes = {ticker}
                seen_edges = {}
                queue = deque([(ticker, 0)])
                while queue:
                    node, level = queue.popleft()
                    if level >= max(depth, 1):
                        continue
                    for next_node, edge in graph.get(node, []):
                        seen_edges[edge["edge_id"]] = edge
                        if len(seen_edges) >= 24:
                            break
                        if edge["relation"] == "BELONGS_TO_SECTOR":
                            continue
                        if next_node not in seen_nodes:
                            seen_nodes.add(next_node)
                            queue.append((next_node, level + 1))
                selected_edges = list(seen_edges.values())

        company_rows = rows_as_dicts(
            con,
            "SELECT canonical_id, ticker, name, sector, industry FROM companies",
        )
        companies = {row["canonical_id"]: row for row in company_rows}
        recent_event_rows = rows_as_dicts(
            con,
            """
            SELECT ee.canonical_id, e.event_id, e.event_type, e.summary, e.known_at
            FROM event_entities ee
            JOIN events e ON ee.event_id = e.event_id
            WHERE e.known_at <= ?
            ORDER BY e.known_at DESC
            """,
            [as_of],
        )
        event_rows = rows_as_dicts(
            con,
            """
            SELECT event_id, event_type, event_date, summary
            FROM events
            WHERE known_at <= ?
            """,
            [as_of],
        )

    events_by_node: dict[str, list[dict]] = defaultdict(list)
    for row in recent_event_rows:
        if len(events_by_node[row["canonical_id"]]) < 3:
            events_by_node[row["canonical_id"]].append(row)
    event_lookup = {row["event_id"]: row for row in event_rows}

    node_types: dict[str, str] = {}
    degree: dict[str, int] = defaultdict(int)
    for edge in selected_edges:
        node_types[edge["subject_id"]] = edge["subject_type"]
        node_types[edge["object_id"]] = edge["object_type"]
        degree[edge["subject_id"]] += 1
        degree[edge["object_id"]] += 1

    nodes = []
    for node_id, node_type in sorted(node_types.items()):
        company = companies.get(node_id)
        event = event_lookup.get(node_id) if node_type == "Event" else None
        if company and company["ticker"]:
            label = company["ticker"]
            name = company["name"]
        elif event:
            label = f"{event['event_type'].replace('_', ' ')} · {event['event_date']}"
            name = event["summary"]
        else:
            label = node_id.replace("_", " ").title()
            name = label
        nodes.append(
            {
                "id": node_id,
                "label": label,
                "type": node_type,
                "name": name,
                "ticker": company["ticker"] if company else None,
                "degree": degree[node_id],
                "recent_events": events_by_node.get(node_id, []),
            }
        )

    return {
        "as_of_ts": as_of.isoformat(sep=" "),
        "nodes": nodes,
        "edges": selected_edges,
    }


@app.get("/dq-checks")
def dq_checks(run_id: str | None = None) -> list[dict]:
    with connect() as con:
        if run_id is None:
            row = con.execute("SELECT run_id FROM pipeline_runs ORDER BY started_at DESC LIMIT 1").fetchone()
            if not row:
                return []
            run_id = row[0]
        rows = rows_as_dicts(
            con,
            """
            SELECT check_id, run_id, check_name, status, severity, failed_count, details_json, created_at
            FROM dq_checks
            WHERE run_id = ?
            ORDER BY severity, check_name
            """,
            [run_id],
        )
    for row in rows:
        row["details_json"] = json.loads(row["details_json"])
    return rows


@app.get("/pipeline-runs")
def pipeline_runs() -> list[dict]:
    with connect() as con:
        return rows_as_dicts(
            con,
            """
            SELECT run_id, pipeline_name, status, started_at, finished_at, params_json
            FROM pipeline_runs
            ORDER BY started_at DESC
            """,
        )


@app.get("/feature-lineage/{feature_id}")
def feature_lineage(feature_id: str) -> dict:
    with connect() as con:
        feature = rows_as_dicts(
            con,
            "SELECT * FROM related_stock_features WHERE feature_id = ?",
            [feature_id],
        )
        if not feature:
            raise HTTPException(status_code=404, detail="Feature not found.")
        lineage = rows_as_dicts(
            con,
            """
            SELECT feature_id, input_type, input_id, input_known_at,
                   contribution_name, contribution_value
            FROM feature_lineage
            WHERE feature_id = ?
            ORDER BY input_type, input_known_at DESC
            """,
            [feature_id],
        )
    feature[0]["explanation_json"] = json.loads(feature[0]["explanation_json"])
    return {"feature": feature[0], "lineage": lineage}
