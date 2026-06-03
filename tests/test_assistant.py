"""End-to-end-ish tests of the parse -> execute path with fakes."""

from __future__ import annotations

from wrike_assistant.assistant import Assistant
from wrike_assistant.intent import plan_from_blocks

from .conftest import FakeAnthropic, FakeWrike


def test_four_action_sentence_executes_all_steps() -> None:
    """'finished copy, ready for review, 2h' -> comment, status, approval, time."""
    fake = FakeAnthropic(
        blocks=[
            FakeAnthropic.tool_use(
                "add_comment", task="Final copy", text="Incorporated the final copy."
            ),
            FakeAnthropic.tool_use("set_status", task="Final copy", status="Review"),
            FakeAnthropic.tool_use("start_approval", task="Final copy"),
            FakeAnthropic.tool_use("log_time", task="Final copy", hours=2),
        ]
    )
    wrike = FakeWrike()
    assistant = Assistant(wrike, fake, model="test")

    report = assistant.run("I incorporated the final copy, it's ready for review, 2h")

    assert report.ok
    assert len(report.steps) == 4
    assert wrike.comments == [("TASK123", "Incorporated the final copy.")]
    assert wrike.statuses == [("TASK123", "STATUS_REVIEW")]
    assert wrike.approvals == ["TASK123"]
    assert wrike.timelogs == [("TASK123", 2.0, "")]


def test_unknown_status_is_reported_not_raised() -> None:
    fake = FakeAnthropic(
        blocks=[FakeAnthropic.tool_use("set_status", task="X", status="Nonexistent")]
    )
    assistant = Assistant(FakeWrike(), fake, model="test")
    report = assistant.run("move X to nonexistent")
    assert not report.ok
    assert "not found" in report.steps[0].summary


def test_plan_from_blocks_ignores_text_blocks() -> None:
    class Text:
        type = "text"
        text = "hello"

    plan = plan_from_blocks([Text(), FakeAnthropic.tool_use("start_approval", task="A")])
    assert len(plan.actions) == 1
    assert plan.actions[0].kind == "start_approval"
