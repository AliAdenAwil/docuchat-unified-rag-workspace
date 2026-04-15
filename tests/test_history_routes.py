from backend.app.routes import history as history_routes


def test_create_and_list_conversations(client, monkeypatch):
    monkeypatch.setattr(
        history_routes.history_service,
        "create_conversation",
        lambda title=None, conversation_id=None, user_id=None: {"id": "conv-1", "title": title, "created_at": "now", "updated_at": "now"},
    )
    monkeypatch.setattr(
        history_routes.history_service,
        "list_conversations",
        lambda user_id=None: [{"id": "conv-1", "title": "Demo", "created_at": "now", "updated_at": "now"}],
    )

    create_resp = client.post("/api/v1/history/conversations", json={"title": "Demo"})
    list_resp = client.get("/api/v1/history/conversations")

    assert create_resp.status_code == 200
    assert create_resp.json()["id"] == "conv-1"
    assert list_resp.status_code == 200
    assert list_resp.json()["conversations"][0]["title"] == "Demo"


def test_get_conversation_found(client, monkeypatch):
    monkeypatch.setattr(
        history_routes.history_service,
        "get_conversation",
        lambda conversation_id, user_id=None: {
            "id": conversation_id,
            "title": "Demo",
            "messages": [{"id": "m1", "role": "user", "content": "hi"}],
        },
    )

    response = client.get("/api/v1/history/conversations/conv-1")
    assert response.status_code == 200
    payload = response.json()
    assert payload["id"] == "conv-1"
    assert payload["messages"][0]["content"] == "hi"


def test_get_conversation_not_found(client, monkeypatch):
    monkeypatch.setattr(history_routes.history_service, "get_conversation", lambda conversation_id, user_id=None: None)

    response = client.get("/api/v1/history/conversations/missing")
    assert response.status_code == 404


def test_create_update_delete_message(client, monkeypatch):
    monkeypatch.setattr(
        history_routes.history_service,
        "ensure_conversation",
        lambda conversation_id=None, title=None, user_id=None: {"id": conversation_id or "conv-1"},
    )
    monkeypatch.setattr(
        history_routes.history_service,
        "add_message",
        lambda conversation_id, role, content, user_id=None: {
            "id": "msg-1",
            "conversation_id": conversation_id,
            "role": role,
            "content": content,
            "created_at": "now",
        },
    )
    monkeypatch.setattr(
        history_routes.history_service,
        "update_message",
        lambda message_id, content, user_id=None: {
            "id": message_id,
            "conversation_id": "conv-1",
            "role": "user",
            "content": content,
            "created_at": "now",
        },
    )
    monkeypatch.setattr(history_routes.history_service, "delete_message", lambda message_id, user_id=None: True)

    create_resp = client.post(
        "/api/v1/history/messages",
        json={"conversation_id": "conv-1", "role": "user", "content": "hello"},
    )
    update_resp = client.patch("/api/v1/history/messages/msg-1", json={"content": "edited"})
    delete_resp = client.delete("/api/v1/history/messages/msg-1")

    assert create_resp.status_code == 200
    assert create_resp.json()["content"] == "hello"
    assert update_resp.status_code == 200
    assert update_resp.json()["content"] == "edited"
    assert delete_resp.status_code == 200
    assert delete_resp.json() == {"deleted": True}


def test_update_and_delete_message_not_found(client, monkeypatch):
    monkeypatch.setattr(history_routes.history_service, "update_message", lambda message_id, content, user_id=None: None)
    monkeypatch.setattr(history_routes.history_service, "delete_message", lambda message_id, user_id=None: False)

    update_resp = client.patch("/api/v1/history/messages/missing", json={"content": "edited"})
    delete_resp = client.delete("/api/v1/history/messages/missing")

    assert update_resp.status_code == 404
    assert delete_resp.status_code == 404


def test_feedback_routes(client, monkeypatch):
    monkeypatch.setattr(
        history_routes.history_service,
        "add_feedback",
        lambda message_id, rating, comment, user_id=None: {
            "id": "fb-1",
            "message_id": message_id,
            "rating": rating,
            "comment": comment,
            "created_at": "now",
        },
    )
    monkeypatch.setattr(
        history_routes.history_service,
        "get_feedback",
        lambda message_id, user_id=None: [
            {"id": "fb-1", "message_id": message_id, "rating": 5, "comment": "good", "created_at": "now"}
        ],
    )

    create_resp = client.post("/api/v1/history/feedback", json={"message_id": "msg-1", "rating": 5, "comment": "good"})
    list_resp = client.get("/api/v1/history/feedback/msg-1")

    assert create_resp.status_code == 200
    assert create_resp.json()["rating"] == 5
    assert list_resp.status_code == 200
    assert list_resp.json()[0]["comment"] == "good"


def test_attachment_routes(client, monkeypatch):
    monkeypatch.setattr(
        history_routes.history_service,
        "save_attachment",
        lambda message_id, filename, mime_type, data, user_id=None: {
            "id": "att-1",
            "message_id": message_id,
            "filename": filename,
            "mime_type": mime_type,
            "file_path": "/tmp/file.txt",
            "created_at": "now",
        },
    )
    monkeypatch.setattr(
        history_routes.history_service,
        "list_attachments",
        lambda message_id, user_id=None: [
            {
                "id": "att-1",
                "message_id": message_id,
                "filename": "file.txt",
                "mime_type": "text/plain",
                "file_path": "/tmp/file.txt",
                "created_at": "now",
            }
        ],
    )

    upload_resp = client.post(
        "/api/v1/history/attachments",
        data={"message_id": "msg-1"},
        files={"file": ("file.txt", b"hello", "text/plain")},
    )
    list_resp = client.get("/api/v1/history/attachments/msg-1")

    assert upload_resp.status_code == 200
    assert upload_resp.json()["filename"] == "file.txt"
    assert list_resp.status_code == 200
    assert list_resp.json()[0]["message_id"] == "msg-1"


def test_history_reset_route(client, monkeypatch):
    monkeypatch.setattr(
        history_routes.history_service,
        "clear_user",
        lambda user_id=None: {
            "conversations_deleted": 1,
            "messages_deleted": 2,
            "feedback_deleted": 0,
            "attachments_deleted": 0,
        },
    )

    response = client.delete("/api/v1/history/reset")
    assert response.status_code == 200
    payload = response.json()
    assert payload["deleted"] is True
    assert payload["conversations_deleted"] == 1
