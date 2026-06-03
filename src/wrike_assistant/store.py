"""SQLite-backed change-feed for Wrike webhook events.

Wrike has no granular audit-history endpoint, so to answer "what changed since
yesterday" with real *transitions* (status moves, comments added) rather than a
bare task snapshot, we record account-webhook events as they arrive and query
them back later.

The store is deliberately tiny and dependency-free (stdlib ``sqlite3``).
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type   TEXT NOT NULL,
    task_id      TEXT,
    author_id    TEXT,
    event_date   TEXT,            -- when Wrike says it happened (ISO 8601)
    received_at  TEXT NOT NULL,   -- when we stored it (ISO 8601, UTC)
    payload      TEXT NOT NULL    -- full raw event JSON
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
CREATE INDEX IF NOT EXISTS idx_events_received ON events(received_at);
"""


@dataclass
class ChangeEvent:
    event_type: str
    task_id: str | None
    author_id: str | None
    event_date: str | None
    received_at: str
    payload: dict[str, Any]

    def describe(self) -> str:
        """One-line, human-readable rendering of the event."""
        kind = self.event_type
        if kind == "TaskStatusChanged":
            new = self.payload.get("newCustomStatusId", "?")
            return f"status → {new}"
        if kind == "CommentAdded":
            return "comment added"
        if kind == "TaskCreated":
            return "created"
        if kind == "TaskDatesChanged":
            return "dates changed"
        if kind == "TaskImportanceChanged":
            return "priority changed"
        return kind


class ChangeFeed:
    """Append-only event log with simple time/task queries."""

    def __init__(self, path: str | Path = "wrike_assistant.sqlite") -> None:
        self.path = str(path)
        with closing(self._connect()) as conn:
            conn.executescript(_SCHEMA)
            conn.commit()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    # -- writes ------------------------------------------------------------

    def record(self, raw_event: dict[str, Any]) -> None:
        """Store one raw Wrike webhook event."""
        self.record_many([raw_event])

    def record_many(self, raw_events: Iterable[dict[str, Any]]) -> int:
        now = datetime.now(timezone.utc).isoformat()
        rows = [
            (
                ev.get("eventType", "Unknown"),
                ev.get("taskId") or ev.get("entityId"),
                ev.get("eventAuthorId"),
                ev.get("lastUpdatedDate") or ev.get("eventDate"),
                now,
                json.dumps(ev),
            )
            for ev in raw_events
        ]
        if not rows:
            return 0
        with closing(self._connect()) as conn:
            conn.executemany(
                "INSERT INTO events "
                "(event_type, task_id, author_id, event_date, received_at, payload) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            conn.commit()
        return len(rows)

    # -- reads -------------------------------------------------------------

    def changes_since(
        self, since: datetime, task_ids: Iterable[str] | None = None
    ) -> list[ChangeEvent]:
        """Events received since ``since``, optionally limited to ``task_ids``."""
        query = "SELECT * FROM events WHERE received_at >= ?"
        params: list[Any] = [since.astimezone(timezone.utc).isoformat()]
        ids = list(task_ids) if task_ids is not None else None
        if ids:
            placeholders = ",".join("?" * len(ids))
            query += f" AND task_id IN ({placeholders})"
            params.extend(ids)
        query += " ORDER BY received_at"
        with closing(self._connect()) as conn:
            rows = conn.execute(query, params).fetchall()
        return [_row_to_event(r) for r in rows]


def _row_to_event(row: sqlite3.Row) -> ChangeEvent:
    return ChangeEvent(
        event_type=row["event_type"],
        task_id=row["task_id"],
        author_id=row["author_id"],
        event_date=row["event_date"],
        received_at=row["received_at"],
        payload=json.loads(row["payload"]),
    )
