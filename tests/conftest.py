"""Shared test fakes: an in-memory Wrike client and a scripted Anthropic client."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class FakeWrike:
    """Records calls and returns canned responses; no network."""

    def __init__(self) -> None:
        self.comments: list[tuple[str, str]] = []
        self.statuses: list[tuple[str, str]] = []
        self.approvals: list[str] = []
        self.timelogs: list[tuple[str, float, str]] = []
        self._status_ids = {"review": "STATUS_REVIEW", "in progress": "STATUS_IP"}

    def find_task_by_title(self, title: str) -> dict[str, Any] | None:
        return {"id": "TASK123", "title": title}

    def get_task(self, task_id: str) -> dict[str, Any]:
        return {"id": task_id, "title": f"Task {task_id}"}

    def find_folder_by_name(self, name: str) -> dict[str, Any] | None:
        return {"id": "FOLDER1", "title": name}

    def folder_task_ids(self, folder_id: str) -> list[str]:
        return ["T1", "T2"]

    def current_user(self) -> dict[str, Any]:
        return {"id": "USER1"}

    def timelogs_for_user(self, user_id: str, start, end) -> list[dict[str, Any]]:
        return [{"hours": 5.0}]

    def add_comment(self, task_id: str, text: str) -> dict[str, Any]:
        self.comments.append((task_id, text))
        return {"id": "CMT"}

    def resolve_status_id(self, name: str) -> str | None:
        return self._status_ids.get(name.lower())

    def set_status(self, task_id: str, status_id: str) -> dict[str, Any]:
        self.statuses.append((task_id, status_id))
        return {"id": task_id}

    def create_approval(self, task_id: str, approver_ids=None) -> dict[str, Any]:
        self.approvals.append(task_id)
        return {"id": "APR"}

    def log_time(self, task_id: str, hours: float, tracked_date=None, comment: str = ""):
        self.timelogs.append((task_id, hours, comment))
        return {"id": "TL"}

    def updated_tasks(self, folder_id: str, since, until=None) -> list[dict[str, Any]]:
        return [{"id": "T1", "title": "Copy updated"}]


@dataclass
class _ToolUse:
    name: str
    input: dict[str, Any]
    type: str = "tool_use"


@dataclass
class _Message:
    content: list[Any]


@dataclass
class _Messages:
    blocks: list[Any]

    def create(self, **_: Any) -> _Message:
        return _Message(content=self.blocks)


@dataclass
class FakeAnthropic:
    """Returns a pre-scripted set of tool_use blocks regardless of input."""

    blocks: list[Any] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.messages = _Messages(self.blocks)

    @staticmethod
    def tool_use(name: str, **inp: Any) -> _ToolUse:
        return _ToolUse(name=name, input=inp)
