from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

from db.duckdb import connect


load_dotenv()


def export_to_neo4j(db_path: str | Path) -> int:
    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USER")
    password = os.getenv("NEO4J_PASSWORD")
    if not all([uri, user, password]):
        raise RuntimeError("NEO4J_URI, NEO4J_USER, and NEO4J_PASSWORD are required for Neo4j export.")

    try:
        from neo4j import GraphDatabase
    except ImportError as exc:
        raise RuntimeError("Install the optional neo4j package before running Neo4j export.") from exc

    with connect(db_path) as con:
        companies = con.execute("SELECT canonical_id, ticker, name FROM companies").fetchall()
        edges = con.execute("SELECT * FROM kg_edges").fetchdf().to_dict("records")

    driver = GraphDatabase.driver(uri, auth=(user, password))
    count = 0
    with driver.session() as session:
        for canonical_id, ticker, name in companies:
            session.run(
                "MERGE (c:Company {canonical_id: $canonical_id}) SET c.ticker = $ticker, c.name = $name",
                canonical_id=canonical_id,
                ticker=ticker,
                name=name,
            )
        for edge in edges:
            session.run(
                """
                MERGE (s {canonical_id: $subject_id})
                MERGE (o {canonical_id: $object_id})
                MERGE (s)-[r:KG_RELATION {edge_id: $edge_id}]->(o)
                SET r.relation = $relation,
                    r.event_id = $event_id,
                    r.source_article_id = $source_article_id,
                    r.evidence_text = $evidence_text,
                    r.confidence = $confidence,
                    r.event_date = $event_date,
                    r.published_at = $published_at,
                    r.known_at = $known_at,
                    r.valid_from = $valid_from,
                    r.valid_to = $valid_to
                """,
                **edge,
            )
            count += 1
    driver.close()
    return count
