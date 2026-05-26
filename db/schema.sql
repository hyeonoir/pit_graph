CREATE TABLE IF NOT EXISTS companies (
    canonical_id TEXT PRIMARY KEY,
    ticker TEXT UNIQUE,
    name TEXT,
    exchange TEXT,
    sector TEXT,
    industry TEXT,
    country TEXT,
    is_public BOOLEAN
);

CREATE TABLE IF NOT EXISTS entity_aliases (
    alias TEXT,
    canonical_id TEXT,
    alias_type TEXT,
    confidence DOUBLE,
    source TEXT
);

CREATE TABLE IF NOT EXISTS prices_eod (
    ticker TEXT,
    date DATE,
    open DOUBLE,
    high DOUBLE,
    low DOUBLE,
    close DOUBLE,
    adjusted_close DOUBLE,
    volume BIGINT,
    source TEXT,
    published_at TIMESTAMP,
    known_at TIMESTAMP,
    ingested_at TIMESTAMP,
    PRIMARY KEY (ticker, date, source)
);

CREATE TABLE IF NOT EXISTS news_articles (
    article_id TEXT PRIMARY KEY,
    title TEXT,
    content TEXT,
    published_at TIMESTAMP,
    known_at TIMESTAMP,
    source_url TEXT,
    source TEXT,
    content_hash TEXT,
    sentiment_score DOUBLE,
    ingested_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS article_tickers (
    article_id TEXT,
    ticker TEXT,
    PRIMARY KEY (article_id, ticker)
);

CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT,
    event_date DATE,
    announced_at TIMESTAMP,
    published_at TIMESTAMP,
    known_at TIMESTAMP,
    summary TEXT,
    confidence DOUBLE,
    source_article_id TEXT
);

CREATE TABLE IF NOT EXISTS event_entities (
    event_id TEXT,
    canonical_id TEXT,
    entity_role TEXT,
    PRIMARY KEY (event_id, canonical_id, entity_role)
);

CREATE TABLE IF NOT EXISTS kg_edges (
    edge_id TEXT PRIMARY KEY,
    subject_id TEXT,
    subject_type TEXT,
    relation TEXT,
    object_id TEXT,
    object_type TEXT,
    event_id TEXT,
    source_article_id TEXT,
    evidence_text TEXT,
    confidence DOUBLE,
    event_date DATE,
    published_at TIMESTAMP,
    known_at TIMESTAMP,
    ingested_at TIMESTAMP,
    valid_from TIMESTAMP,
    valid_to TIMESTAMP
);

CREATE TABLE IF NOT EXISTS related_stock_features (
    feature_id TEXT PRIMARY KEY,
    run_id TEXT,
    as_of_ts TIMESTAMP,
    target_ticker TEXT,
    related_ticker TEXT,
    corr_20d DOUBLE,
    corr_60d DOUBLE,
    rolling_corr_score DOUBLE,
    news_cooccurrence_score DOUBLE,
    event_coexposure_score DOUBLE,
    graph_proximity_score DOUBLE,
    combined_score DOUBLE,
    explanation TEXT,
    explanation_json TEXT,
    created_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS feature_lineage (
    feature_id TEXT,
    input_type TEXT,
    input_id TEXT,
    input_known_at TIMESTAMP,
    contribution_name TEXT,
    contribution_value DOUBLE
);

CREATE TABLE IF NOT EXISTS dq_checks (
    check_id TEXT PRIMARY KEY,
    run_id TEXT,
    check_name TEXT,
    status TEXT,
    severity TEXT,
    failed_count INTEGER,
    details_json TEXT,
    created_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id TEXT PRIMARY KEY,
    pipeline_name TEXT,
    status TEXT,
    started_at TIMESTAMP,
    finished_at TIMESTAMP,
    params_json TEXT
);
