from __future__ import annotations

import asyncio
import hashlib
import time
from datetime import datetime, timezone
from pathlib import Path

from db.duckdb import connect, rows_as_dicts
from pipelines.canonicalization import canonicalize
from pipelines.llm_extractor import ExtractionBatch, ExtractedTriple, async_extract_article_events


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)


def _node_id(name: str, entity_type: str) -> str:
    canonical = canonicalize(name)
    if canonical and "company" in entity_type.lower():
        return canonical
    clean = "".join(ch if ch.isalnum() else "_" for ch in name.strip().upper())
    return f"{entity_type.upper()}_{clean}".strip("_")[:80]


def _edge_id(triple: ExtractedTriple) -> str:
    stable = (
        f"{triple.source_article_id}:{triple.subject_name}:{triple.relation}:"
        f"{triple.object_name}:{triple.event_date}:{triple.evidence_text}"
    )
    return "llm_edge_" + hashlib.sha256(stable.encode("utf-8")).hexdigest()[:24]


def _event_edge_id(event_id: str, canonical_id: str) -> str:
    return "llm_edge_event_" + hashlib.sha256(f"{event_id}:{canonical_id}".encode("utf-8")).hexdigest()[:24]


def _event_id(article_id: str, index: int, summary: str) -> str:
    stable = f"{article_id}:{index}:{summary}"
    return "llm_evt_" + hashlib.sha256(stable.encode("utf-8")).hexdigest()[:24]


def _role_rows(event_id: str, entities: list[str], role: str) -> list[tuple[str, str, str]]:
    rows = []
    for entity in entities:
        canonical = canonicalize(entity)
        if canonical:
            rows.append((event_id, canonical, role))
    return rows


def _format_duration(seconds: float) -> str:
    minutes, secs = divmod(max(int(seconds), 0), 60)
    return f"{minutes:02d}:{secs:02d}"


async def _extract_article_batches(
    articles: list[dict],
    max_retries: int,
    concurrency: int,
    progress_every: int,
) -> list[tuple[dict, ExtractionBatch | None, str | None]]:
    total = len(articles)
    semaphore = asyncio.Semaphore(max(concurrency, 1))
    started_at = time.monotonic()
    completed = 0
    failed = 0

    async def run_one(index: int, article: dict) -> tuple[dict, ExtractionBatch | None, str | None]:
        nonlocal completed, failed
        async with semaphore:
            try:
                content = (article["content"] or "")[:3500]
                batch = await async_extract_article_events(article["article_id"], article["title"], content, max_retries=max_retries)
                error = None
            except Exception as exc:
                batch = None
                error = f"{exc.__class__.__name__}: {str(exc)[:220]}"
                failed += 1
                print(f"LLM extraction failed for {article['article_id']}: {error}", flush=True)
            completed += 1
            if completed == total or completed == 1 or (progress_every > 0 and completed % progress_every == 0):
                elapsed = time.monotonic() - started_at
                avg = elapsed / completed
                eta = avg * (total - completed)
                print(
                    "LLM extraction "
                    f"{completed}/{total} complete, failed={failed}, "
                    f"elapsed={_format_duration(elapsed)}, eta={_format_duration(eta)}",
                    flush=True,
                )
            return article, batch, error

    return await asyncio.gather(*(run_one(index, article) for index, article in enumerate(articles, start=1)))


def extract_recent_articles_to_graph(
    db_path: str | Path,
    max_articles: int = 5,
    min_published_at: datetime | None = None,
    max_retries: int = 0,
    concurrency: int = 3,
    progress_every: int = 10,
) -> dict[str, int]:
    completed_at = _utc_now_naive()
    with connect(db_path) as con:
        params: list = []
        filters = ["a.source = 'eodhd'"]
        if min_published_at:
            filters.append("a.published_at >= ?")
            params.append(min_published_at)
        articles = rows_as_dicts(
            con,
            f"""
            SELECT a.article_id, a.title, a.content, a.published_at, a.known_at,
                   (
                       CASE WHEN lower(a.title || ' ' || a.content) LIKE '%ai%' THEN 2 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%semiconductor%' THEN 3 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%chip%' THEN 2 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%gpu%' THEN 3 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%accelerator%' THEN 3 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%memory%' THEN 2 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%tsmc%' THEN 3 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%nvidia%' THEN 3 ELSE 0 END
                     + CASE WHEN lower(a.title || ' ' || a.content) LIKE '%broadcom%' THEN 2 ELSE 0 END
                   ) AS theme_score
            FROM news_articles a
            WHERE {' AND '.join(filters)}
              AND NOT EXISTS (
                  SELECT 1 FROM events e
                  WHERE e.source_article_id = a.article_id
              )
            ORDER BY theme_score DESC, a.published_at DESC
            LIMIT ?
            """,
            [*params, max_articles],
        )
        article_tickers = rows_as_dicts(
            con,
            """
            SELECT article_id, ticker
            FROM article_tickers
            WHERE article_id IN (SELECT article_id FROM news_articles WHERE source = 'eodhd')
            """,
        )

    event_rows = []
    entity_rows = []
    edge_rows = []
    failed = 0
    tickers_by_article: dict[str, set[str]] = {}
    for row in article_tickers:
        tickers_by_article.setdefault(row["article_id"], set()).add(row["ticker"])

    if articles:
        print(
            f"Starting LLM extraction for {len(articles)} articles "
            f"with concurrency={max(concurrency, 1)}, retries={max_retries}",
            flush=True,
        )
    extracted = asyncio.run(_extract_article_batches(articles, max_retries, concurrency, progress_every)) if articles else []

    for article, batch, error in extracted:
        if batch is None:
            failed += 1
            continue

        for event_index, event in enumerate(batch.events, start=1):
            known_at = max(article["known_at"], completed_at)
            event_date = event.event_date or article["published_at"].date()
            event_id = _event_id(article["article_id"], event_index, event.summary)
            event_entity_rows = []
            event_rows.append(
                (
                    event_id,
                    event.event_type,
                    event_date,
                    event.announced_at or article["published_at"],
                    article["published_at"],
                    known_at,
                    event.summary,
                    event.confidence,
                    article["article_id"],
                )
            )
            event_entity_rows.extend(_role_rows(event_id, event.subject_entities, "subject"))
            event_entity_rows.extend(_role_rows(event_id, event.object_entities, "object"))
            for ticker in event.tickers:
                canonical = canonicalize(ticker)
                if canonical:
                    event_entity_rows.append((event_id, canonical, "mentioned"))
            if not event_entity_rows:
                event_entity_rows.extend((event_id, ticker, "mentioned") for ticker in sorted(tickers_by_article.get(article["article_id"], set())))
            entity_rows.extend(event_entity_rows)
            for canonical_id in sorted({row[1] for row in event_entity_rows}):
                edge_rows.append(
                    (
                        _event_edge_id(event_id, canonical_id),
                        canonical_id,
                        "Company",
                        "AFFECTED_BY_EVENT",
                        event_id,
                        "Event",
                        event_id,
                        article["article_id"],
                        event.evidence_text,
                        event.confidence,
                        event_date,
                        article["published_at"],
                        known_at,
                        completed_at,
                        known_at,
                        None,
                    )
                )

        for triple in batch.triples:
            subject_id = _node_id(triple.subject_name, triple.subject_type)
            object_id = _node_id(triple.object_name, triple.object_type)
            triple_known_at = triple.known_at or article["known_at"]
            triple_published_at = triple.published_at or article["published_at"]
            triple_event_date = triple.event_date or article["published_at"].date()
            known_at = max(article["known_at"], completed_at, triple_known_at.replace(tzinfo=None) if triple_known_at.tzinfo else triple_known_at)
            edge_rows.append(
                (
                    _edge_id(triple),
                    subject_id,
                    triple.subject_type,
                    triple.relation,
                    object_id,
                    triple.object_type,
                    None,
                    article["article_id"],
                    triple.evidence_text,
                    triple.confidence,
                    triple_event_date,
                    triple_published_at.replace(tzinfo=None) if triple_published_at.tzinfo else triple_published_at,
                    known_at,
                    completed_at,
                    known_at,
                    None,
                )
            )

    edge_rows = list({row[0]: row for row in edge_rows}.values())

    with connect(db_path) as con:
        for event in event_rows:
            con.execute("DELETE FROM event_entities WHERE event_id = ?", [event[0]])
            con.execute("DELETE FROM events WHERE event_id = ?", [event[0]])
        for edge in edge_rows:
            con.execute("DELETE FROM kg_edges WHERE edge_id = ?", [edge[0]])
        if event_rows:
            con.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", event_rows)
        if entity_rows:
            deduped_entities = sorted(set(entity_rows))
            con.executemany("INSERT INTO event_entities VALUES (?, ?, ?)", deduped_entities)
        if edge_rows:
            con.executemany("INSERT INTO kg_edges VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", edge_rows)

    return {
        "articles_considered": len(articles),
        "articles_failed": failed,
        "events_inserted": len(event_rows),
        "edges_inserted": len(edge_rows),
    }
