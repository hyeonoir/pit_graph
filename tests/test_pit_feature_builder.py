from db.duckdb import connect


def test_feature_builder_never_uses_future_known_at(seeded_db):
    with connect(seeded_db) as con:
        leaked = con.execute(
            """
            SELECT COUNT(*)
            FROM feature_lineage l
            JOIN related_stock_features f ON l.feature_id = f.feature_id
            WHERE l.input_known_at > f.as_of_ts
            """
        ).fetchone()[0]
    assert leaked == 0
