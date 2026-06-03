"""Missing-hours check and small date helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from .wrike_client import WrikeClient


@dataclass
class TimesheetReport:
    day: date
    logged_hours: float
    expected_hours: float

    @property
    def missing_hours(self) -> float:
        return max(0.0, self.expected_hours - self.logged_hours)

    @property
    def is_complete(self) -> bool:
        return self.logged_hours + 1e-9 >= self.expected_hours

    def render(self) -> str:
        if self.is_complete:
            return f"{self.day}: {self.logged_hours:g}h logged — all good."
        return (
            f"{self.day}: only {self.logged_hours:g}h logged of "
            f"{self.expected_hours:g}h expected — {self.missing_hours:g}h missing."
        )


def check_missing_hours(
    wrike: WrikeClient, expected_daily_hours: float, day: date | None = None
) -> TimesheetReport:
    """Sum the current user's timelogs for ``day`` (default: yesterday)."""
    target = day or (date.today() - timedelta(days=1))
    user = wrike.current_user()
    logs = wrike.timelogs_for_user(user["id"], target, target)
    total = sum(float(entry.get("hours", 0)) for entry in logs)
    return TimesheetReport(target, total, expected_daily_hours)


def parse_since(value: str) -> datetime:
    """Best-effort parse of a 'since' expression into an aware datetime (UTC).

    Supports 'yesterday', 'today', and ISO-8601 timestamps. Anything else falls
    back to 24 hours ago.
    """
    now = datetime.now(timezone.utc)
    text = value.strip().lower()
    if text in {"yesterday", "since yesterday"}:
        return (now - timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
    if text in {"today", "since today"}:
        return now.replace(hour=0, minute=0, second=0, microsecond=0)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        return now - timedelta(days=1)
