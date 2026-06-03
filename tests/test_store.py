from __future__ import annotations

from datetime import datetime, timedelta, timezone

from wrike_assistant.store import ChangeFeed


def _feed(tmp_path) -> ChangeFeed:
    return ChangeFeed(tmp_path / "feed.sqlite")


def test_record_and_query_by_time(tmp_path) -> None:
    feed = _feed(tmp_path)
    feed.record_many(
        [
            {"eventType": "TaskCreated", "taskId": "T1", "eventAuthorId": "U1"},
            {
                "eventType": "TaskStatusChanged",
                "taskId": "T2",
                "newCustomStatusId": "REVIEW",
            },
        ]
    )
    since = datetime.now(timezone.utc) - timedelta(minutes=1)
    events = feed.changes_since(since)
    assert len(events) == 2
    assert events[0].event_type == "TaskCreated"
    assert events[1].describe() == "status → REVIEW"


def test_query_filters_by_task_ids(tmp_path) -> None:
    feed = _feed(tmp_path)
    feed.record_many(
        [
            {"eventType": "CommentAdded", "taskId": "T1"},
            {"eventType": "CommentAdded", "taskId": "T9"},
        ]
    )
    since = datetime.now(timezone.utc) - timedelta(minutes=1)
    events = feed.changes_since(since, task_ids=["T1"])
    assert [e.task_id for e in events] == ["T1"]


def test_old_events_excluded(tmp_path) -> None:
    feed = _feed(tmp_path)
    feed.record({"eventType": "TaskCreated", "taskId": "T1"})
    future = datetime.now(timezone.utc) + timedelta(minutes=5)
    assert feed.changes_since(future) == []
