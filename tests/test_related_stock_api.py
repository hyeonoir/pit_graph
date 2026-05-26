from fastapi.testclient import TestClient

from backend.main import app


client = TestClient(app)


def test_related_stock_api_returns_ranked_explainable_results(seeded_db):
    response = client.get("/related-stocks/NVDA.US", params={"as_of_ts": "2024-12-31 22:00:00", "limit": 4})
    assert response.status_code == 200
    rows = response.json()
    assert rows
    assert rows == sorted(rows, key=lambda row: row["combined_score"], reverse=True)
    assert rows[0]["explanation"]
    assert rows[0]["explanation_json"]["contributions"]


def test_graph_api_filters_edges_by_known_at(seeded_db):
    response = client.get("/kg", params={"ticker": "NVDA.US", "as_of_ts": "2024-03-01 00:00:00", "depth": 2})
    assert response.status_code == 200
    rows = response.json()["edges"]
    assert rows
    assert all(edge["known_at"] <= "2024-03-01 00:00:00" for edge in rows)


def test_price_api_uses_adjusted_close(seeded_db):
    response = client.get(
        "/prices/NVDA.US",
        params={"from": "2024-01-02", "to": "2024-01-05", "as_of_ts": "2024-12-31 22:00:00"},
    )
    assert response.status_code == 200
    rows = response.json()
    assert rows
    assert rows[0]["price"] == rows[0]["adjusted_close"]
