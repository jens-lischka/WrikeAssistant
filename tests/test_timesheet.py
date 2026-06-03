from __future__ import annotations

from datetime import date, datetime, timezone

from wrike_assistant.timesheet import TimesheetReport, parse_since


def test_missing_hours_math() -> None:
    report = TimesheetReport(day=date(2026, 6, 2), logged_hours=5, expected_hours=8)
    assert report.missing_hours == 3
    assert not report.is_complete


def test_complete_day() -> None:
    report = TimesheetReport(day=date(2026, 6, 2), logged_hours=8, expected_hours=8)
    assert report.is_complete
    assert report.missing_hours == 0


def test_parse_since_iso() -> None:
    assert parse_since("2026-06-01T00:00:00Z") == datetime(
        2026, 6, 1, tzinfo=timezone.utc
    )


def test_parse_since_yesterday_is_aware() -> None:
    assert parse_since("yesterday").tzinfo is not None
