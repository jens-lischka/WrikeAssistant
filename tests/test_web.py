from __future__ import annotations

from fastapi.testclient import TestClient

from wrike_assistant.web import app

client = TestClient(app)


def test_index_serves_chat_page() -> None:
    res = client.get("/")
    assert res.status_code == 200
    assert "Wrike Assistant" in res.text
    assert 'id="message"' in res.text


def test_webhook_stores_event(tmp_path, monkeypatch) -> None:
    # Point the change-feed at a temp file and clear the cached singleton.
    from wrike_assistant import web

    monkeypatch.setenv("CHANGE_FEED_PATH", str(tmp_path / "feed.sqlite"))
    web._feed.cache_clear()

    res = client.post(
        "/webhooks/wrike",
        json=[{"eventType": "TaskCreated", "taskId": "T1"}],
    )
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "stored": "1"}
