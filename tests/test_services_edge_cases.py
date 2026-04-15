import requests
from datetime import timedelta
from sqlalchemy import create_engine

from backend.app.services import retention_service as retention_module
from backend.app.services.rest_service import RESTService
from backend.app.services.retention_service import RetentionService
from backend.app.services.sql_service import SQLService


def test_rest_service_chooses_name_endpoint_without_llm():
    service = RESTService()
    choice = service._choose_endpoint([{"role": "user", "content": "get pokemon pikachu"}])
    assert choice["endpoint_name"] == "find_pokemon_by_name"
    assert choice["params"]["name"] == "pikachu"


def test_rest_service_retries_when_payload_name_mismatch(monkeypatch):
    service = RESTService()

    class FakeResponse:
        def __init__(self, payload):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    calls = []

    def fake_get(url, timeout):
        calls.append(url)
        if "pikachu" in url:
            return FakeResponse({"id": 25, "name": "pikachu", "types": []})
        return FakeResponse({"id": 1, "name": "bulbasaur", "types": []})

    monkeypatch.setattr(requests, "get", fake_get)

    result = service.chat([{"role": "user", "content": "get pokemon pikachu"}])
    assert result.endpoint == "find_pokemon_by_name"
    assert result.data["name"] == "pikachu"
    assert any("pikachu" in call for call in calls)


def test_sql_fallback_prefers_name_column_for_names_query(tmp_path):
    db_path = tmp_path / "demo.db"
    service = SQLService()
    service.engine = create_engine(f"sqlite:///{db_path}", future=True)

    with service.engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT)")

    sql = service._fallback_sql([{"role": "user", "content": "give me names of users"}])
    assert sql.lower().startswith("select name from users")


def test_sql_fallback_prefers_name_and_email_for_combined_request(tmp_path):
    db_path = tmp_path / "demo_combined.db"
    service = SQLService()
    service.engine = create_engine(f"sqlite:///{db_path}", future=True)

    with service.engine.begin() as conn:
        conn.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY, name TEXT, email TEXT)")

    sql = service._fallback_sql([{"role": "user", "content": "give me names and email of the users"}])
    assert sql.lower().startswith("select name, email from users")


def test_sql_deterministic_summary_non_empty():
    service = SQLService()
    summary = service._deterministic_summary("SELECT * FROM users", [{"id": 1, "name": "Ava"}])
    assert "rows returned" in summary.lower()
    assert "rows (first 3)" in summary.lower()


def test_retention_enforce_for_user_runs_pruning(monkeypatch):
    service = RetentionService()

    captured = {"touch": 0, "prune_docs": 0}

    monkeypatch.setattr(retention_module.history_service, "touch_user", lambda user_id: captured.__setitem__("touch", captured["touch"] + 1))
    monkeypatch.setattr(
        retention_module.history_service,
        "prune_conversations",
        lambda user_id, max_keep: {"conversations_deleted": 2},
    )
    monkeypatch.setattr(retention_module.vector_store, "prune_documents", lambda user_id, max_keep: captured.__setitem__("prune_docs", 3) or 3)
    monkeypatch.setattr(service, "_purge_inactive_users_if_due", lambda: 0)

    summary = service.enforce_for_user("user-1")
    assert captured["touch"] == 1
    assert captured["prune_docs"] == 3
    assert summary["conversations_pruned"] == 2
    assert summary["documents_pruned"] == 3
    assert summary["inactive_users_purged"] == 0


def test_retention_purges_inactive_users(monkeypatch):
    service = RetentionService()
    service._purge_interval = timedelta(seconds=0)

    cleared: list[str] = []
    deleted_docs: list[str] = []
    removed_activity: list[str] = []

    monkeypatch.setattr(retention_module.history_service, "get_inactive_users", lambda inactivity_days: ["inactive-a", "inactive-b"])
    monkeypatch.setattr(retention_module.history_service, "clear_user", lambda user_id: cleared.append(user_id) or {})
    monkeypatch.setattr(retention_module.vector_store, "delete_all", lambda user_id=None: deleted_docs.append(user_id or ""))
    monkeypatch.setattr(retention_module.history_service, "remove_user_activity", lambda user_id: removed_activity.append(user_id))

    purged = service._purge_inactive_users_if_due()
    assert purged == 2
    assert cleared == ["inactive-a", "inactive-b"]
    assert deleted_docs == ["inactive-a", "inactive-b"]
    assert removed_activity == ["inactive-a", "inactive-b"]
