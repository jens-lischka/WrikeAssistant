"""Orchestration: parse a message, optionally confirm, then execute.

This is the layer that turns an :class:`~wrike_assistant.intent.ActionPlan` into
real Wrike API calls. It deliberately keeps a *plan -> preview -> execute* shape
so a confirmation step can sit in between (one sentence fans out into several
irreversible writes).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .intent import (
    Action,
    ActionPlan,
    AddComment,
    LogTime,
    SetStatus,
    StartApproval,
    WhatChanged,
    parse_actions,
)
from .wrike_client import WrikeClient

if TYPE_CHECKING:
    from .store import ChangeFeed


@dataclass
class StepResult:
    action: Action
    summary: str
    ok: bool = True


@dataclass
class ExecutionReport:
    steps: list[StepResult] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(s.ok for s in self.steps)

    def render(self) -> str:
        lines = [("✓" if s.ok else "✗") + " " + s.summary for s in self.steps]
        return "\n".join(lines) if lines else "Nothing to do."


class Assistant:
    """Coordinates the intent parser and the Wrike client."""

    def __init__(
        self,
        wrike: WrikeClient,
        anthropic_client,
        model: str,
        feed: "ChangeFeed | None" = None,
    ) -> None:
        self.wrike = wrike
        self._anthropic = anthropic_client
        self._model = model
        self._feed = feed
        # Remember the last task so follow-up sentences can omit it.
        self._last_task: str | None = None

    # -- planning ----------------------------------------------------------

    def plan(self, message: str) -> ActionPlan:
        return parse_actions(self._anthropic, self._model, message)

    @staticmethod
    def preview(plan: ActionPlan) -> str:
        """Human-readable description of what *would* happen."""
        if plan.is_empty():
            return "I couldn't find any actions in that message."
        return "\n".join(f"  {i+1}. {_describe(a)}" for i, a in enumerate(plan.actions))

    # -- execution ---------------------------------------------------------

    def execute(self, plan: ActionPlan) -> ExecutionReport:
        report = ExecutionReport()
        for action in plan.actions:
            try:
                report.steps.append(self._run(action))
            except Exception as exc:  # surface, don't abort the whole batch
                report.steps.append(
                    StepResult(action, f"{_describe(action)} — failed: {exc}", ok=False)
                )
        return report

    def run(self, message: str) -> ExecutionReport:
        """Convenience: plan and execute in one call (no confirmation)."""
        return self.execute(self.plan(message))

    # -- per-action handlers ----------------------------------------------

    def _run(self, action: Action) -> StepResult:
        if isinstance(action, WhatChanged):
            return StepResult(action, self._what_changed(action))

        task_id = self._resolve_task(getattr(action, "task"))

        if isinstance(action, AddComment):
            self.wrike.add_comment(task_id, action.text)
            return StepResult(action, f"Commented on task {task_id}.")

        if isinstance(action, SetStatus):
            status_id = self.wrike.resolve_status_id(action.status)
            if not status_id:
                return StepResult(
                    action, f"Status '{action.status}' not found.", ok=False
                )
            self.wrike.set_status(task_id, status_id)
            return StepResult(action, f"Set status to '{action.status}'.")

        if isinstance(action, StartApproval):
            # TODO: resolve default approvers for the task/project; Wrike needs
            # approver contact ids. Passing none starts an approval with the
            # account default behavior.
            self.wrike.create_approval(task_id, approver_ids=None)
            return StepResult(action, "Started approval.")

        if isinstance(action, LogTime):
            self.wrike.log_time(task_id, action.hours, comment=action.comment)
            return StepResult(action, f"Logged {action.hours}h.")

        return StepResult(action, f"Unsupported action: {action.kind}", ok=False)

    # -- helpers -----------------------------------------------------------

    def _resolve_task(self, task_ref: str) -> str:
        """Resolve a task reference (id or title) to a task id."""
        ref = task_ref or self._last_task or ""
        if not ref:
            raise ValueError("No task specified and no prior task in context.")
        # Wrike task ids are opaque alphanumeric strings (e.g. 'IEAA...'); treat a
        # value that resolves directly as an id, otherwise search by title.
        if _looks_like_id(ref):
            self._last_task = ref
            return ref
        task = self.wrike.find_task_by_title(ref)
        if not task:
            raise ValueError(f"No task found matching '{ref}'.")
        self._last_task = task["id"]
        return task["id"]

    def _what_changed(self, action: WhatChanged) -> str:
        from .timesheet import parse_since  # local import to avoid a cycle

        since = parse_since(action.since)
        folder_id = self._resolve_folder(action.project)

        # Preferred path: rich transitions from the webhook change-feed.
        if self._feed is not None:
            task_ids = self.wrike.folder_task_ids(folder_id)
            titles = {tid: tid for tid in task_ids}
            events = self._feed.changes_since(since, task_ids)
            if events:
                # Resolve titles lazily, only for tasks that actually changed.
                changed = {e.task_id for e in events if e.task_id}
                for tid in changed:
                    try:
                        titles[tid] = self.wrike.get_task(tid).get("title", tid)
                    except Exception:
                        pass
                lines = [
                    f"{titles.get(e.task_id, e.task_id)}: {e.describe()}"
                    for e in events
                ]
                return f"Changes in '{action.project}' since {action.since}:\n" + "\n".join(
                    f"  • {line}" for line in lines
                )

        # Fallback: snapshot of tasks updated in the window.
        tasks = self.wrike.updated_tasks(folder_id, since)
        if not tasks:
            return f"Nothing changed in '{action.project}' since {action.since}."
        bullets = "; ".join(t.get("title", t["id"]) for t in tasks[:20])
        return f"Changed in '{action.project}' since {action.since}: {bullets}"

    def _resolve_folder(self, project_ref: str) -> str:
        """Resolve a project/folder reference (id or name) to a folder id."""
        if _looks_like_id(project_ref):
            return project_ref
        folder = self.wrike.find_folder_by_name(project_ref)
        if not folder:
            raise ValueError(f"No project/folder found matching '{project_ref}'.")
        return folder["id"]


def _describe(action: Action) -> str:
    if isinstance(action, AddComment):
        return f"Comment on '{action.task}': {action.text!r}"
    if isinstance(action, SetStatus):
        return f"Set '{action.task}' status to '{action.status}'"
    if isinstance(action, StartApproval):
        return f"Start approval on '{action.task}'"
    if isinstance(action, LogTime):
        return f"Log {action.hours}h on '{action.task}'"
    if isinstance(action, WhatChanged):
        return f"Summarize changes in '{action.project}' since {action.since}"
    return action.kind


def _looks_like_id(ref: str) -> bool:
    """Heuristic: Wrike ids are uppercase-alphanumeric with no spaces."""
    return ref.isalnum() and ref.upper() == ref and not ref.isdigit()
