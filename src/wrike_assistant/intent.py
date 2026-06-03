"""Natural-language -> structured action plan, via Claude tool calling.

The model is given the user's sentence and a set of tools (one per Wrike
action). It responds by emitting tool calls, which we collect into an ordered
:class:`ActionPlan`. We never let the model *execute* anything here; it only
plans. Execution (and any confirmation) happens in :mod:`assistant`.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

# --- structured action types ---------------------------------------------


class AddComment(BaseModel):
    kind: Literal["add_comment"] = "add_comment"
    task: str = Field(description="Task title or id the comment belongs to.")
    text: str


class SetStatus(BaseModel):
    kind: Literal["set_status"] = "set_status"
    task: str
    status: str = Field(description="Target status name, e.g. 'Review'.")


class StartApproval(BaseModel):
    kind: Literal["start_approval"] = "start_approval"
    task: str


class LogTime(BaseModel):
    kind: Literal["log_time"] = "log_time"
    task: str
    hours: float
    comment: str = ""


class WhatChanged(BaseModel):
    kind: Literal["what_changed"] = "what_changed"
    project: str = Field(description="Project/folder name to summarize.")
    since: str = Field(
        default="yesterday",
        description="Natural-language or ISO time, e.g. 'yesterday'.",
    )


Action = AddComment | SetStatus | StartApproval | LogTime | WhatChanged


class ActionPlan(BaseModel):
    """An ordered list of actions parsed from one user utterance."""

    actions: list[Action] = Field(default_factory=list)

    def is_empty(self) -> bool:
        return not self.actions


# --- tool schemas exposed to Claude --------------------------------------

_TASK_PROP = {
    "type": "string",
    "description": "Task title or id. If the user gives a title, pass it verbatim.",
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "add_comment",
        "description": "Add a note/comment to a Wrike task.",
        "input_schema": {
            "type": "object",
            "properties": {"task": _TASK_PROP, "text": {"type": "string"}},
            "required": ["task", "text"],
        },
    },
    {
        "name": "set_status",
        "description": "Change a task's status (e.g. to 'Review', 'In Progress', 'Completed').",
        "input_schema": {
            "type": "object",
            "properties": {
                "task": _TASK_PROP,
                "status": {"type": "string", "description": "Target status name."},
            },
            "required": ["task", "status"],
        },
    },
    {
        "name": "start_approval",
        "description": "Start/trigger the approval process on a task.",
        "input_schema": {
            "type": "object",
            "properties": {"task": _TASK_PROP},
            "required": ["task"],
        },
    },
    {
        "name": "log_time",
        "description": "Log tracked time (hours) to a task's timesheet for today.",
        "input_schema": {
            "type": "object",
            "properties": {
                "task": _TASK_PROP,
                "hours": {"type": "number"},
                "comment": {"type": "string"},
            },
            "required": ["task", "hours"],
        },
    },
    {
        "name": "what_changed",
        "description": "Summarize what changed on a project/folder since a given time.",
        "input_schema": {
            "type": "object",
            "properties": {
                "project": {"type": "string"},
                "since": {"type": "string"},
            },
            "required": ["project"],
        },
    },
]

_NAME_TO_MODEL: dict[str, type[BaseModel]] = {
    "add_comment": AddComment,
    "set_status": SetStatus,
    "start_approval": StartApproval,
    "log_time": LogTime,
    "what_changed": WhatChanged,
}

SYSTEM_PROMPT = (
    "You translate a user's message about their Wrike work into one or more "
    "concrete actions by calling the provided tools. A single sentence often "
    "implies several actions in sequence — e.g. 'I finished the copy, ready for "
    "review, 2h' means: add a comment, set status to Review, start approval, and "
    "log 2 hours, all on the same task. Infer the task from context; if no task "
    "is named, reuse the most recently mentioned one. Call tools in the order the "
    "actions should happen. Do not ask questions; make a best-effort plan."
)


def parse_actions(client: Any, model: str, message: str) -> ActionPlan:
    """Use Claude tool-use to turn ``message`` into an :class:`ActionPlan`.

    ``client`` is an ``anthropic.Anthropic`` instance (injected so tests can mock
    it). Any tool calls in the response become actions, in order.
    """
    response = client.messages.create(
        model=model,
        max_tokens=1024,
        system=SYSTEM_PROMPT,
        tools=TOOLS,
        tool_choice={"type": "auto"},
        messages=[{"role": "user", "content": message}],
    )
    return plan_from_blocks(response.content)


def plan_from_blocks(content: list[Any]) -> ActionPlan:
    """Build an :class:`ActionPlan` from Anthropic response content blocks."""
    actions: list[Action] = []
    for block in content:
        if getattr(block, "type", None) != "tool_use":
            continue
        model_cls = _NAME_TO_MODEL.get(block.name)
        if model_cls is None:
            continue
        actions.append(model_cls(**block.input))  # type: ignore[arg-type]
    return ActionPlan(actions=actions)
