from types import SimpleNamespace

from backend.app.routes import chat as chat_routes


def test_chat_success_with_history(client, monkeypatch):
    recorded = {"added": []}

    monkeypatch.setattr(
        chat_routes.history_service,
        "ensure_conversation",
        lambda conversation_id=None, title=None, user_id=None: {"id": "conv-1", "title": title},
    )

    def fake_add_message(conversation_id: str, role: str, content: str, user_id: str | None = None):
        recorded["added"].append((conversation_id, role, content))
        return {"id": "msg-1", "conversation_id": conversation_id, "role": role, "content": content}

    monkeypatch.setattr(chat_routes.history_service, "add_message", fake_add_message)
    monkeypatch.setattr(chat_routes.rag_service, "answer", lambda **kwargs: "assistant reply")

    response = client.post(
        "/api/chat",
        json={
            "messages": [{"role": "user", "content": "Hello"}],
            "save_history": True,
            "title": "My convo",
        },
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["content"] == "assistant reply"
    assert payload["conversation_id"] == "conv-1"
    assert recorded["added"][0] == ("conv-1", "user", "Hello")
    assert recorded["added"][1] == ("conv-1", "assistant", "assistant reply")


def test_chat_rejects_empty_messages(client):
    response = client.post("/api/chat", json={"messages": []})
    assert response.status_code == 400
    assert response.json()["detail"] == "At least one message required"


def test_chat_rejects_without_user_message(client):
    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "assistant", "content": "Only assistant"}]},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "No user message found"


def test_chat_returns_500_on_unexpected_error(client, monkeypatch):
    monkeypatch.setattr(chat_routes.rag_service, "answer", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("boom")))
    response = client.post(
        "/api/chat",
        json={"messages": [{"role": "user", "content": "Hi"}]},
    )
    assert response.status_code == 500
    assert "boom" in response.json()["detail"]


def test_ingest_content_success(client, monkeypatch):
    monkeypatch.setattr(
        chat_routes.ingestion_service,
        "ingest_content",
        lambda content, title=None, user_id=None: {
            "status": "ok",
            "chunks_created": 3,
            "source_type": "manual",
            "source_title": title or "manual",
        },
    )

    response = client.post("/api/ingest", json={"content": "short content", "title": "T"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["chunks_stored"] == 3
    assert payload["source_type"] == "manual"


def test_ingest_url_success(client, monkeypatch):
    monkeypatch.setattr(
        chat_routes.ingestion_service,
        "ingest_source",
        lambda url, title=None, user_id=None: {
            "status": "ok",
            "chunks_created": 5,
            "source_type": "wikipedia",
            "source_title": "SQLite",
        },
    )

    response = client.post("/api/ingest", json={"url": "https://en.wikipedia.org/wiki/SQLite"})
    assert response.status_code == 200
    assert response.json()["chunks_stored"] == 5


def test_ingest_rejects_invalid_request(client):
    response = client.post("/api/ingest", json={})
    assert response.status_code == 400
    assert "Provide either content or a URL" in response.json()["detail"]


def test_ingest_maps_service_error_to_400(client, monkeypatch):
    monkeypatch.setattr(
        chat_routes.ingestion_service,
        "ingest_text",
        lambda text, source=None, user_id=None: {"status": "error", "message": "bad input", "chunks_created": 0},
    )

    response = client.post("/api/ingest", json={"url": "free text not a url"})
    assert response.status_code == 400
    assert response.json()["detail"] == "bad input"


def test_ingest_value_error_returns_400(client, monkeypatch):
    monkeypatch.setattr(
        chat_routes.ingestion_service,
        "ingest_source",
        lambda url, title=None, user_id=None: (_ for _ in ()).throw(ValueError("Local or internal URLs are not allowed for ingestion")),
    )

    response = client.post("/api/ingest", json={"url": "http://localhost:3000"})
    assert response.status_code == 400
    assert "not allowed" in response.json()["detail"]


def test_health_healthy(client, monkeypatch):
    monkeypatch.setattr(chat_routes.llm_service, "health", lambda: True)
    monkeypatch.setattr(chat_routes.vector_store, "get_stats", lambda user_id=None: {"document_count": 10, "collection_name": "documents"})

    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "healthy"
    assert payload["llm"] == "online"


def test_health_unhealthy_on_exception(client, monkeypatch):
    monkeypatch.setattr(chat_routes.llm_service, "health", lambda: (_ for _ in ()).throw(RuntimeError("down")))

    response = client.get("/api/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "unhealthy"
    assert "down" in payload["error"]


def test_stats_success(client, monkeypatch):
    monkeypatch.setattr(chat_routes.vector_store, "get_stats", lambda user_id=None: {"document_count": 7, "collection_name": "documents"})

    response = client.get("/api/stats")
    assert response.status_code == 200
    assert response.json() == {"documents_in_store": 7, "collection": "documents"}


def test_stats_failure(client, monkeypatch):
    monkeypatch.setattr(chat_routes.vector_store, "get_stats", lambda user_id=None: (_ for _ in ()).throw(RuntimeError("vector failed")))

    response = client.get("/api/stats")
    assert response.status_code == 500
    assert "vector failed" in response.json()["detail"]


def test_list_indexed_documents_success(client, monkeypatch):
    monkeypatch.setattr(
        chat_routes.vector_store,
        "list_documents",
        lambda limit=20, source_contains=None, user_id=None: [
            {
                "id": "doc_1",
                "source": "https://en.wikipedia.org/wiki/Puntland",
                "doc_id": "parent_1",
                "chunk_index": 0,
                "total_chunks": 5,
                "created_at": "2026-04-11T00:00:00",
                "snippet": "Puntland is a region in Somalia...",
            }
        ],
    )

    response = client.get("/api/index/documents?limit=10&source_contains=puntland")
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["documents"][0]["source"].endswith("Puntland")


def test_list_indexed_documents_failure(client, monkeypatch):
    monkeypatch.setattr(
        chat_routes.vector_store,
        "list_documents",
        lambda limit=20, source_contains=None, user_id=None: (_ for _ in ()).throw(RuntimeError("index failed")),
    )

    response = client.get("/api/index/documents")
    assert response.status_code == 500
    assert "index failed" in response.json()["detail"]


def test_reset_indexed_documents_success(client, monkeypatch):
    monkeypatch.setattr(chat_routes.vector_store, "get_stats", lambda user_id=None: {"document_count": 5, "collection_name": "documents"})
    monkeypatch.setattr(chat_routes.vector_store, "delete_all", lambda user_id=None: None)

    calls = {"count": 0}

    def fake_get_stats_sequence(user_id=None):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"document_count": 5, "collection_name": "documents"}
        return {"document_count": 0, "collection_name": "documents"}

    monkeypatch.setattr(chat_routes.vector_store, "get_stats", fake_get_stats_sequence)

    response = client.delete("/api/index/documents")
    assert response.status_code == 200
    payload = response.json()
    assert payload["deleted"] is True
    assert payload["documents_before"] == 5
    assert payload["documents_after"] == 0


def test_reset_all_data_success(client, monkeypatch):
    calls = {"count": 0}

    def fake_get_stats_sequence(user_id=None):
        calls["count"] += 1
        if calls["count"] == 1:
            return {"document_count": 7, "collection_name": "documents"}
        return {"document_count": 0, "collection_name": "documents"}

    monkeypatch.setattr(chat_routes.vector_store, "get_stats", fake_get_stats_sequence)
    monkeypatch.setattr(chat_routes.vector_store, "delete_all", lambda user_id=None: None)
    monkeypatch.setattr(
        chat_routes.history_service,
        "clear_user",
        lambda user_id=None: {
            "conversations_deleted": 2,
            "messages_deleted": 5,
            "feedback_deleted": 0,
            "attachments_deleted": 1,
        },
    )

    response = client.delete("/api/reset")
    assert response.status_code == 200
    payload = response.json()
    assert payload["deleted"] is True
    assert payload["index_documents_before"] == 7
    assert payload["index_documents_after"] == 0
    assert payload["conversations_deleted"] == 2


def test_root_endpoint_has_expected_keys(client):
    response = client.get("/")
    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "Document Chat API"
    assert set(payload["endpoints"]) >= {"chat", "ingest", "health", "stats", "sql", "rest", "history"}
