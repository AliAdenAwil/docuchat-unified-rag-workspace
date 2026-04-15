from types import SimpleNamespace

from backend.app.routes import rest as rest_routes
from backend.app.routes import sql as sql_routes


def test_sql_route_success(client, monkeypatch):
    monkeypatch.setattr(
        sql_routes.sql_service,
        "chat",
        lambda messages: SimpleNamespace(
            response="Result: 1 row",
            sql="SELECT 1",
            rows=[{"value": 1}],
            error=None,
        ),
    )

    response = client.post("/api/v1/sql/chat", json={"messages": [{"role": "user", "content": "Run query"}]})
    assert response.status_code == 200
    payload = response.json()
    assert payload["sql"] == "SELECT 1"
    assert payload["rows"] == [{"value": 1}]


def test_sql_route_failure(client, monkeypatch):
    monkeypatch.setattr(sql_routes.sql_service, "chat", lambda messages: (_ for _ in ()).throw(RuntimeError("sql broke")))

    response = client.post("/api/v1/sql/chat", json={"messages": [{"role": "user", "content": "Run query"}]})
    assert response.status_code == 500
    assert "sql broke" in response.json()["detail"]


def test_rest_route_success(client, monkeypatch):
    monkeypatch.setattr(
        rest_routes.rest_service,
        "chat",
        lambda messages: SimpleNamespace(
            response="Found resource",
            endpoint="find_pokemon_by_name",
            data={"name": "pikachu"},
            error=None,
        ),
    )

    response = client.post("/api/v1/rest/chat", json={"messages": [{"role": "user", "content": "Find pikachu"}]})
    assert response.status_code == 200
    payload = response.json()
    assert payload["endpoint"] == "find_pokemon_by_name"
    assert payload["data"]["name"] == "pikachu"


def test_rest_route_failure(client, monkeypatch):
    monkeypatch.setattr(rest_routes.rest_service, "chat", lambda messages: (_ for _ in ()).throw(RuntimeError("rest broke")))

    response = client.post("/api/v1/rest/chat", json={"messages": [{"role": "user", "content": "Find pikachu"}]})
    assert response.status_code == 500
    assert "rest broke" in response.json()["detail"]


def test_sql_request_validation_error(client):
    response = client.post("/api/v1/sql/chat", json={})
    assert response.status_code == 422


def test_rest_request_validation_error(client):
    response = client.post("/api/v1/rest/chat", json={})
    assert response.status_code == 422
