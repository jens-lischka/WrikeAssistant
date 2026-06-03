"""Typer CLI for the Wrike Assistant."""

from __future__ import annotations

import typer

from .assistant import Assistant
from .config import get_settings
from .digest import build_daily_digest, parse_digest_projects
from .store import ChangeFeed
from .timesheet import check_missing_hours
from .wrike_client import WrikeClient

app = typer.Typer(help="Conversational interface for Wrike.", no_args_is_help=True)


def _build_assistant() -> Assistant:
    import anthropic  # imported lazily so `--help` works without the dep wired up

    settings = get_settings()
    if not settings.wrike_token:
        raise typer.BadParameter("WRIKE_TOKEN is not set (see .env.example).")
    if not settings.anthropic_api_key:
        raise typer.BadParameter("ANTHROPIC_API_KEY is not set (see .env.example).")
    wrike = WrikeClient(settings.wrike_token, settings.wrike_base_url)
    anthropic_client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    feed = ChangeFeed(settings.change_feed_path)
    return Assistant(wrike, anthropic_client, settings.anthropic_model, feed=feed)


@app.command()
def ask(
    message: str = typer.Argument(..., help="What you want to do, in plain English."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip the confirmation."),
) -> None:
    """Parse one message, preview the plan, and (after confirmation) execute it."""
    assistant = _build_assistant()
    plan = assistant.plan(message)
    typer.echo("Planned actions:")
    typer.echo(assistant.preview(plan))
    if plan.is_empty():
        raise typer.Exit(1)
    if not yes and not typer.confirm("Proceed?", default=True):
        typer.echo("Aborted.")
        raise typer.Exit(0)
    report = assistant.execute(plan)
    typer.echo("\n" + report.render())


@app.command()
def chat() -> None:
    """Interactive loop. Type 'quit' to exit."""
    assistant = _build_assistant()
    typer.echo("Wrike Assistant. Type 'quit' to exit.")
    while True:
        try:
            message = typer.prompt("you")
        except (EOFError, KeyboardInterrupt):
            break
        if message.strip().lower() in {"quit", "exit"}:
            break
        plan = assistant.plan(message)
        typer.echo(assistant.preview(plan))
        if plan.is_empty():
            continue
        if typer.confirm("Proceed?", default=True):
            typer.echo(assistant.execute(plan).render())


@app.command("timesheet-check")
def timesheet_check() -> None:
    """Report whether yesterday's hours are complete."""
    settings = get_settings()
    if not settings.wrike_token:
        raise typer.BadParameter("WRIKE_TOKEN is not set (see .env.example).")
    wrike = WrikeClient(settings.wrike_token, settings.wrike_base_url)
    report = check_missing_hours(wrike, settings.expected_daily_hours)
    typer.echo(report.render())


@app.command("daily-digest")
def daily_digest() -> None:
    """Print the daily digest: missing hours + per-project changes."""
    settings = get_settings()
    if not settings.wrike_token:
        raise typer.BadParameter("WRIKE_TOKEN is not set (see .env.example).")
    wrike = WrikeClient(settings.wrike_token, settings.wrike_base_url)
    feed = ChangeFeed(settings.change_feed_path)
    projects = parse_digest_projects(settings.digest_projects)
    typer.echo(
        build_daily_digest(wrike, feed, settings.expected_daily_hours, projects)
    )


if __name__ == "__main__":
    app()
