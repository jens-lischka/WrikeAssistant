from __future__ import annotations

from datetime import datetime, timezone

from wrike_assistant.assistant import Assistant
from wrike_assistant.digest import build_daily_digest, parse_digest_projects
from wrike_assistant.intent import WhatChanged
from wrike_assistant.store import ChangeFeed

from .conftest import FakeAnthropic, FakeWrike


def test_parse_digest_projects() -> None:
    parsed = parse_digest_projects("Spring Campaign=IEAA1, Brand=IEAA2 , bad")
    assert parsed == {"Spring Campaign": "IEAA1", "Brand": "IEAA2"}


def test_daily_digest_includes_timesheet_and_changes(tmp_path) -> None:
    feed = ChangeFeed(tmp_path / "feed.sqlite")
    feed.record({"eventType": "TaskStatusChanged", "taskId": "T1", "newCustomStatusId": "REVIEW"})
    wrike = FakeWrike()

    out = build_daily_digest(wrike, feed, 8.0, {"Spring": "FOLDER1"})

    assert "Timesheet" in out
    assert "3h missing" in out  # 5 logged of 8 expected (FakeWrike)
    assert "Spring:" in out
    assert "status → REVIEW" in out


def test_what_changed_uses_feed(tmp_path) -> None:
    feed = ChangeFeed(tmp_path / "feed.sqlite")
    feed.record({"eventType": "CommentAdded", "taskId": "T1"})
    assistant = Assistant(FakeWrike(), FakeAnthropic(), model="test", feed=feed)

    summary = assistant._what_changed(WhatChanged(project="Spring", since="yesterday"))

    assert "Spring" in summary
    assert "comment added" in summary
