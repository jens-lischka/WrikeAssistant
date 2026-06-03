"""Daily digest: yesterday's missing-hours warning + per-project change summary.

Designed to be run once a day (cron, Cloud Scheduler, GitHub Action, ...). It
builds a single text blob you can deliver however you like (email, Slack, stdout).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from .store import ChangeFeed
from .timesheet import check_missing_hours
from .wrike_client import WrikeClient


def parse_digest_projects(spec: str) -> dict[str, str]:
    """Parse ``"Name=folderId,Other=id2"`` into ``{name: folder_id}``."""
    result: dict[str, str] = {}
    for pair in spec.split(","):
        pair = pair.strip()
        if not pair or "=" not in pair:
            continue
        name, folder_id = pair.split("=", 1)
        result[name.strip()] = folder_id.strip()
    return result


def build_daily_digest(
    wrike: WrikeClient,
    feed: ChangeFeed,
    expected_daily_hours: float,
    projects: dict[str, str],
) -> str:
    """Return the rendered digest for the previous day."""
    lines: list[str] = []

    # 1) Missing-hours warning for yesterday.
    ts = check_missing_hours(wrike, expected_daily_hours)
    lines.append("⏱  Timesheet")
    lines.append(f"   {ts.render()}")

    # 2) Per-project changes since the start of yesterday.
    since = (datetime.now(timezone.utc) - timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    lines.append("")
    lines.append("📋  Project changes since yesterday")
    if not projects:
        lines.append("   (no projects configured — set DIGEST_PROJECTS)")
    for name, folder_id in projects.items():
        task_ids = wrike.folder_task_ids(folder_id)
        events = feed.changes_since(since, task_ids)
        if not events:
            lines.append(f"   {name}: no changes")
            continue
        lines.append(f"   {name}:")
        for ev in events:
            label = ev.task_id or "?"
            lines.append(f"     • {label}: {ev.describe()}")

    return "\n".join(lines)
