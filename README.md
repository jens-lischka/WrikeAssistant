# Wrike Assistant

A conversational interface for [Wrike](https://www.wrike.com). Users type plain
English (e.g. *"I incorporated the final copy, it is ready for review, 2h"*) and
the assistant translates the intent into the right sequence of Wrike API calls:

1. Add the note as a **comment** on the task
2. Change the task **status** (e.g. → *Review*)
3. Start the **approval** process
4. Log the **time** (2h) to the timesheet

It can also answer *"what has changed on my project since yesterday?"* and nudge
you when hours from the previous day are missing.

> **Status:** starter scaffold. The Wrike client and orchestration are real; a
> few spots are intentionally left as clearly-marked stubs (`TODO`) so you can
> wire them to your account's workflow/status IDs.

## How it works

```
User (CLI or web chat)
        │  free text
        ▼
  Intent parser (Claude tool-use)   src/wrike_assistant/intent.py
        │  structured action plan
        ▼
  Orchestrator  (+ confirmation)    src/wrike_assistant/assistant.py
        │
        ▼
  Wrike API client                  src/wrike_assistant/wrike_client.py
        └─▶ comments / status / approvals / timelogs / queries
```

The natural-language → action-plan mapping is done by Claude with
**tool calling**: each Wrike action is exposed as a tool schema, the model picks
which to call with which arguments, and the orchestrator executes them (after an
optional confirmation, since one sentence fans out into several irreversible
writes).

## Feasibility notes (read before extending)

- **Approvals don't auto-trigger from API status changes.** Wrike treats the API
  as automation, and auto-approvals configured on a workflow do **not** fire when
  the status is set via API. We therefore call the *Create Approval* endpoint
  explicitly after changing status. See `create_approval` in `wrike_client.py`.
- **No granular audit-history endpoint.** "What changed since yesterday" is built
  from the `updatedDate` task filter for a snapshot, and (recommended for rich
  summaries) from **account webhooks** recorded into a local change-feed. The
  webhook receiver is sketched in `web.py` but storage is left to you.
- **Auth:** uses a Wrike **permanent token** (fine for single-user / prototype).
  Swap to OAuth 2.0 for a multi-user rollout so timelogs/approvals are attributed
  to each real user.

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env   # then fill in WRIKE_TOKEN and ANTHROPIC_API_KEY
```

Get a Wrike permanent token: Wrike → **Apps & Integrations** → **API** →
*Create token*.

## Usage

CLI:

```bash
wrike-assistant chat                 # interactive loop
wrike-assistant ask "I incorporated the final copy, it's ready for review, 2h"
wrike-assistant timesheet-check      # report missing hours for yesterday
```

Web chat (FastAPI):

```bash
uvicorn wrike_assistant.web:app --reload
# POST /chat  {"message": "...", "confirm": false}
```

## Layout

| File | Responsibility |
|---|---|
| `config.py` | Settings from env (`pydantic-settings`) |
| `wrike_client.py` | Thin Wrike API v4 client: comments, status, approvals, timelogs, queries |
| `intent.py` | Claude tool-use parser: text → `ActionPlan` |
| `assistant.py` | Orchestrates parse → confirm → execute; "what changed" summaries |
| `timesheet.py` | Missing-hours check |
| `cli.py` | Typer CLI |
| `web.py` | FastAPI web-chat + webhook receiver stub |

## Tests

```bash
pytest
```

Tests cover the intent-plan execution path with a mocked Wrike client (no network
or API keys required).
