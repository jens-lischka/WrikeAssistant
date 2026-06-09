"""Minimal FastAPI web-chat surface + a Wrike webhook receiver stub.

Run with: ``uvicorn wrike_assistant.web:app --reload``
"""

from __future__ import annotations

import hashlib
import hmac
import json
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .assistant import Assistant
from .config import get_settings
from .store import ChangeFeed
from .wrike_client import WrikeClient

app = FastAPI(title="Wrike Assistant")

_STATIC = Path(__file__).parent / "static"


@app.get("/")
def index() -> FileResponse:
    """Serve the chat web page."""
    return FileResponse(_STATIC / "index.html")


@lru_cache
def _feed() -> ChangeFeed:
    return ChangeFeed(get_settings().change_feed_path)


@lru_cache
def _assistant() -> Assistant:
    import anthropic

    settings = get_settings()
    wrike = WrikeClient(settings.wrike_token, settings.wrike_base_url)
    anthropic_client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    return Assistant(wrike, anthropic_client, settings.anthropic_model, feed=_feed())


class ChatRequest(BaseModel):
    message: str
    confirm: bool = False  # when False, return the plan preview without executing


class ChatResponse(BaseModel):
    reply: str
    executed: bool


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> ChatResponse:
    assistant = _assistant()
    plan = assistant.plan(req.message)
    if plan.is_empty():
        return ChatResponse(reply="I couldn't find any actions there.", executed=False)
    if not req.confirm:
        preview = assistant.preview(plan)
        return ChatResponse(
            reply=f"I'll do the following — resend with confirm=true:\n{preview}",
            executed=False,
        )
    return ChatResponse(reply=assistant.execute(plan).render(), executed=True)


@app.post("/webhooks/wrike")
async def wrike_webhook(
    request: Request, x_hook_signature: str | None = Header(default=None)
) -> dict[str, str]:
    """Receive Wrike account webhook events.

    Verifies the HMAC-SHA256 signature, then (TODO) records events into a
    change-feed so "what changed since yesterday" can be answered richly.
    """
    body = await request.body()
    settings = get_settings()
    if settings.wrike_webhook_secret and x_hook_signature:
        expected = hmac.new(
            settings.wrike_webhook_secret.encode(), body, hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(expected, x_hook_signature):
            return {"status": "invalid-signature"}
    # Wrike delivers a JSON array of events. Persist them to the change-feed.
    events = json.loads(body or b"[]")
    if isinstance(events, dict):
        events = [events]
    stored = _feed().record_many(events)
    return {"status": "ok", "stored": str(stored)}
