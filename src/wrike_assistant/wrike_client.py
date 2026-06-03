"""Thin synchronous client for the Wrike API v4.

Only the surface needed by the assistant is implemented:

* find a task by title
* add a comment
* change the custom status
* create an approval (we call this explicitly because Wrike does NOT
  auto-trigger workflow approvals when the status is set via API)
* log time on a task
* query tasks updated since a timestamp ("what changed")
* query timelogs for the missing-hours check
* resolve workflow custom-status ids

Docs: https://developers.wrike.com/api/v4/
"""

from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any

import httpx


class WrikeError(RuntimeError):
    """Raised when the Wrike API returns an error response."""


class WrikeClient:
    """Minimal Wrike API v4 wrapper using a permanent token (Bearer auth)."""

    def __init__(
        self,
        token: str,
        base_url: str = "https://www.wrike.com/api/v4",
        *,
        client: httpx.Client | None = None,
        timeout: float = 30.0,
    ) -> None:
        if not token:
            raise ValueError("A Wrike token is required.")
        self.base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(
            base_url=self.base_url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
        )

    # -- low level ---------------------------------------------------------

    def _request(self, method: str, path: str, **kwargs: Any) -> list[dict[str, Any]]:
        resp = self._client.request(method, path, **kwargs)
        if resp.status_code >= 400:
            raise WrikeError(
                f"{method} {path} -> {resp.status_code}: {resp.text}"
            )
        payload = resp.json()
        # Wrike wraps results as {"kind": "...", "data": [...]}.
        return payload.get("data", [])

    # -- identity ----------------------------------------------------------

    def current_user(self) -> dict[str, Any]:
        """Return the contact record for the token's owner."""
        data = self._request("GET", "/contacts", params={"me": "true"})
        if not data:
            raise WrikeError("Could not resolve current user.")
        return data[0]

    # -- tasks -------------------------------------------------------------

    def find_task_by_title(self, title: str) -> dict[str, Any] | None:
        """Return the first task whose title matches (case-insensitive contains).

        Wrike's ``title`` filter matches on a substring. We return the first hit;
        a production version should disambiguate when several match.
        """
        data = self._request(
            "GET",
            "/tasks",
            params={"title": title, "fields": '["customStatusId"]'},
        )
        return data[0] if data else None

    def get_task(self, task_id: str) -> dict[str, Any]:
        data = self._request(
            "GET", f"/tasks/{task_id}", params={"fields": '["customStatusId"]'}
        )
        if not data:
            raise WrikeError(f"Task {task_id} not found.")
        return data[0]

    def set_status(self, task_id: str, custom_status_id: str) -> dict[str, Any]:
        """Set a task's custom status by its workflow status id."""
        data = self._request(
            "PUT", f"/tasks/{task_id}", data={"customStatus": custom_status_id}
        )
        return data[0]

    def updated_tasks(
        self, folder_id: str, since: datetime, until: datetime | None = None
    ) -> list[dict[str, Any]]:
        """Tasks in a folder/project updated within a time window."""
        window: dict[str, str] = {"start": _iso(since)}
        if until is not None:
            window["end"] = _iso(until)
        return self._request(
            "GET",
            f"/folders/{folder_id}/tasks",
            params={
                "updatedDate": json.dumps(window),
                "descendants": "true",
                "fields": '["customStatusId","responsibleIds"]',
            },
        )

    # -- folders / projects ------------------------------------------------

    def find_folder_by_name(self, name: str) -> dict[str, Any] | None:
        """Find a folder/project by exact (case-insensitive) title.

        Wrike's folder list has no server-side title filter, so we fetch the
        account's folder tree and match locally. Returns the first hit.
        """
        folders = self._request("GET", "/folders")
        wanted = name.strip().lower()
        for folder in folders:
            if folder.get("title", "").lower() == wanted:
                return folder
        return None

    def folder_task_ids(self, folder_id: str) -> list[str]:
        """Return ids of all (descendant) tasks under a folder/project."""
        tasks = self._request(
            "GET",
            f"/folders/{folder_id}/tasks",
            params={"descendants": "true", "fields": "[]"},
        )
        return [t["id"] for t in tasks]

    # -- comments ----------------------------------------------------------

    def add_comment(self, task_id: str, text: str) -> dict[str, Any]:
        data = self._request("POST", f"/tasks/{task_id}/comments", data={"text": text})
        return data[0]

    # -- approvals ---------------------------------------------------------

    def create_approval(
        self, task_id: str, approver_ids: list[str] | None = None
    ) -> dict[str, Any]:
        """Start an approval on a task.

        Called explicitly because Wrike does not auto-start workflow approvals
        when the status is changed via API.
        """
        payload: dict[str, Any] = {}
        if approver_ids:
            payload["approvers"] = json.dumps(approver_ids)
        data = self._request("POST", f"/tasks/{task_id}/approvals", data=payload)
        return data[0]

    # -- timelogs ----------------------------------------------------------

    def log_time(
        self,
        task_id: str,
        hours: float,
        tracked_date: date | None = None,
        comment: str = "",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "hours": hours,
            "trackedDate": (tracked_date or date.today()).isoformat(),
        }
        if comment:
            payload["comment"] = comment
        data = self._request("POST", f"/tasks/{task_id}/timelogs", data=payload)
        return data[0]

    def timelogs_for_user(
        self, user_id: str, start: date, end: date
    ) -> list[dict[str, Any]]:
        """Timelogs for a user within an inclusive ``trackedDate`` range."""
        window = {"start": start.isoformat(), "end": end.isoformat()}
        return self._request(
            "GET",
            f"/contacts/{user_id}/timelogs",
            params={"trackedDate": json.dumps(window)},
        )

    # -- workflows ---------------------------------------------------------

    def resolve_status_id(self, status_name: str) -> str | None:
        """Find a custom-status id by (case-insensitive) name across workflows."""
        workflows = self._request("GET", "/workflows")
        wanted = status_name.strip().lower()
        for wf in workflows:
            for status in wf.get("customStatuses", []):
                if status.get("name", "").lower() == wanted:
                    return status["id"]
        return None

    def close(self) -> None:
        self._client.close()


def _iso(dt: datetime) -> str:
    """Format a datetime as the ``YYYY-MM-DDThh:mm:ssZ`` Wrike expects."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
