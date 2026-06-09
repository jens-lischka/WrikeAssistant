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
  from **account webhooks** recorded into a local SQLite change-feed
  (`store.py`), so it reports real *transitions* (status moves, comments added).
  If the feed is empty it falls back to the `updatedDate` task filter for a
  snapshot. Point a Wrike account webhook at `POST /webhooks/wrike`.
- **Auth:** uses a Wrike **permanent token** (fine for single-user / prototype).
  Swap to OAuth 2.0 for a multi-user rollout so timelogs/approvals are attributed
  to each real user.

## Testing on GitHub — no local setup needed

If you don't have a development machine set up, you can run everything from the
browser:

### 1. See the tests pass (GitHub Actions)
Every push runs the test suite automatically (`.github/workflows/ci.yml`). Open
the **Actions** tab on GitHub to see the green ✓. The tests use fakes, so they
need **no secrets**.

### 2. Run it for real (GitHub Codespaces)
1. On the repo page, click **Code → Codespaces → Create codespace**. This opens a
   ready-to-use environment in your browser (Python + deps already installed).
2. Store your keys as **Codespaces secrets** (no `.env` file): GitHub →
   **Settings → Codespaces → Secrets** → add `WRIKE_TOKEN` and
   `ANTHROPIC_API_KEY`. They are injected as environment variables automatically
   (see `.devcontainer/devcontainer.json`).
3. In the Codespace terminal, either run a one-off command:
   ```bash
   wrike-assistant ask "I incorporated the final copy on <task>, ready for review, 2h"
   ```
   …or start the **web chat** and open it in your browser:
   ```bash
   uvicorn wrike_assistant.web:app --host 0.0.0.0 --port 8000
   ```
   Codespaces will pop up a notification to **open the forwarded port 8000** (or
   see the **Ports** tab). Click it — that `https://…app.github.dev` URL is your
   web chat. The home page (`/`) is the chat UI; type a message, review the plan,
   and click **Confirm & run**.

> Secrets stored this way never touch the repo — this is the recommended way to
> supply credentials, instead of committing them.

## Local setup (if you have Python + Git)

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
wrike-assistant daily-digest         # missing hours + per-project changes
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
| `wrike_client.py` | Thin Wrike API v4 client: comments, status, approvals, timelogs, folder/task queries |
| `intent.py` | Claude tool-use parser: text → `ActionPlan` |
| `assistant.py` | Orchestrates parse → confirm → execute; "what changed" summaries |
| `store.py` | SQLite change-feed: records webhook events, queries by time/task |
| `timesheet.py` | Missing-hours check |
| `digest.py` | Daily digest: missing hours + per-project change summary |
| `cli.py` | Typer CLI |
| `web.py` | FastAPI web-chat + Wrike webhook receiver (persists to the change-feed) |

## Change-feed & daily digest

1. In Wrike, create an **account webhook** pointing at
   `https://<your-host>/webhooks/wrike` (optionally set `WRIKE_WEBHOOK_SECRET`
   to verify the `X-Hook-Signature`).
2. Events (`TaskStatusChanged`, `CommentAdded`, …) are stored in the SQLite
   change-feed at `CHANGE_FEED_PATH`.
3. Configure `DIGEST_PROJECTS` (e.g. `Spring=IEAAABC123,Brand=IEAAXYZ789`) and
   schedule `wrike-assistant daily-digest` once a day (cron / Cloud Scheduler /
   GitHub Action) to deliver the missing-hours warning plus per-project changes.

## Tests

```bash
pytest
```

Tests cover the intent-plan execution path with a mocked Wrike client (no network
or API keys required).
