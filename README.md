# PIT-Aware AI Semiconductor Event Graph & Related Stock Explorer

Local interview PoC for a Data Engineer / Platform Engineering role at an AI investing organization. The demo shows a reproducible point-in-time-safe data platform slice: seeded market data, event knowledge graph, related-stock features, lineage, and data quality checks.

This is not a chatbot, not a trading bot, and does not claim real investment performance.

## Why PIT Consistency Matters

Investment features must only use information that was available at the decision timestamp. This project stores `known_at` on every input that can affect a feature and enforces `known_at <= as_of_ts` in feature building and API reads. Prices use `adjusted_close`, and seeded EOD prices become usable at `date 21:00:00 UTC`, not merely by calendar date.

## Architecture

```mermaid
flowchart LR
    Seed["Seeded deterministic data"] --> DuckDB["DuckDB source of truth"]
    EODHD["Phase 2 EODHD client"] -. optional .-> DuckDB
    LLM["Phase 2 LLM extractor"] -. optional .-> DuckDB
    DuckDB --> Features["PIT feature builder"]
    DuckDB --> DQ["DQ/PIT checks"]
    Features --> DuckDB
    DQ --> DuckDB
    DuckDB --> API["FastAPI"]
    API --> UI["React quant dashboard"]
    DuckDB -. optional export .-> Neo4j["Neo4j graph layer"]
    Airflow["Phase 2 Airflow DAGs"] -. orchestrates .-> EODHD
    Airflow -. orchestrates .-> LLM
    Airflow -. orchestrates .-> Features
    Airflow -. orchestrates .-> DQ
```

## Schema Overview

DuckDB database: `data/demo.duckdb`

Core tables:

- `companies`, `entity_aliases`
- `prices_eod`
- `news_articles`, `article_tickers`
- `events`, `event_entities`
- `kg_edges`
- `related_stock_features`, `feature_lineage`
- `dq_checks`, `pipeline_runs`

PIT fields:

- `event_date`: when the business event occurred or is said to occur
- `published_at`: when the source was published
- `ingested_at`: when the system ingested it
- `known_at`: earliest timestamp the system may use it
- `valid_from`, `valid_to`: temporal validity interval for KG facts
- `as_of_ts`: selected decision timestamp

## Feature Scoring

For each target and candidate related ticker:

```text
combined_score = 100 * normalized_as_of(
    0.35 * rolling_corr_score
  + 0.20 * news_cooccurrence_score
  + 0.25 * event_coexposure_score
  + 0.20 * graph_proximity_score
)
```

Inputs:

- Rolling correlation from adjusted-close log returns with PIT-safe price availability.
- News co-occurrence from articles known as of `as_of_ts`, with exponential time decay.
- Event co-exposure from shared events/themes/technologies, confidence, and time decay.
- Graph proximity from shortest evidence paths across PIT-valid KG edges.

Every recommendation includes a plain-English explanation, contribution breakdown, top event evidence, KG path, article/event IDs, and source `known_at` timestamps.

## Run Seeded Demo

Prerequisites:

- `uv`
- Node/npm
- Docker, optional

```bash
make setup
make seed
make backend
```

In a second terminal:

```bash
make frontend
```

Open:

- Frontend: http://localhost:5173
- API health: http://localhost:8000/health

## Add Limited Live EODHD/GPT Data

The live path is intentionally capped so a small OpenAI balance is not consumed accidentally.

```bash
make ingest-live
```

Equivalent explicit command:

```bash
uv run python scripts/ingest_live_data.py \
  --from 2025-01-01 \
  --to 2026-05-26 \
  --news-limit-per-ticker 2 \
  --max-llm-articles 5 \
  --llm-max-retries 0 \
  --llm-concurrency 3 \
  --progress-every 10
```

This loads EODHD adjusted-close prices, fetches only a small number of recent news items per ticker, runs GPT extraction on a capped set of AI semiconductor-relevant articles, rebuilds PIT features, and reruns DQ checks. Increase the two limits only when you deliberately want more API usage.

Docker Phase 1:

```bash
docker compose up --build
```

## Test

```bash
make test
```

Minimum coverage includes canonicalization, PIT lineage, DQ leakage detection, related-stock API ranking, KG PIT filtering, adjusted-close price API behavior, and invalid LLM JSON rejection.

## Interview Demo Script

1. Run `make seed` and show `data/demo.duckdb` was created.
2. Start backend and frontend.
3. Select `NVDA.US` and `2024-12-31 22:00:00`.
4. Explain that the UI is not retrieving live data; it is reading PIT-safe seeded data from DuckDB.
5. Show related-stock ranking and open lineage for the top recommendation.
6. Click KG edges to show evidence, source article, event, and `known_at`.
7. Change `as_of_ts` earlier and show fewer events/KG edges are visible.
8. Show the adjusted-close chart and event markers.
9. Show DQ/PIT checks and explain lineage validation.
10. Close with Phase 2: Airflow, EODHD, LLM extraction, optional Neo4j export.

## Phase 2 Integrations

Phase 2 files exist but are not required for the seeded demo:

- Airflow DAGs in `dags/`
- EODHD REST client in `pipelines/eodhd_client.py`
- LLM extraction schema/parser/client in `pipelines/llm_extractor.py`
- Optional Neo4j export in `pipelines/neo4j_export.py`

The local `.env` can define:

- `EODHD_API_KEY`
- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `OPENAI_MODEL`
- `NEO4J_URI`
- `NEO4J_USER`
- `NEO4J_PASSWORD`

Secrets are not required for Phase 1 and are not printed by the application.

## Limitations

- Seeded data is synthetic and designed for platform demonstration.
- Feature scores are explainability-oriented prototypes, not validated alpha signals.
- No real-time streaming.
- No chatbot.
- No live portfolio construction or execution.
- Phase 2 ingestion clients are interfaces/scaffolds; production persistence and recovery policies would need hardening.

## Productionization Plan

- Replace local DuckDB with Snowflake, PostgreSQL, or a lakehouse-backed analytical store.
- Add Airflow orchestration with explicit task retries, SLAs, backfills, and environment promotion.
- Add EODHD ingestion with raw landing tables, idempotent upserts, and corporate-action adjustment policy.
- Add LLM extraction with evaluation sets, adjudication, confidence thresholds, and evidence-span QA.
- Add Neo4j or graph-serving cache for low-latency traversal while keeping warehouse tables authoritative.
- Add Great Expectations or dbt-style DQ checks with alerting.
- Add RBAC, audit logging, and secret management.
- Add model evaluation and backtesting with strict point-in-time joins.
