# Pabrik Konten - Core Foundation

Phase 1 provides the first runnable foundation: authenticated Google Sheets intake, PostgreSQL persistence, an idempotent source-row contract, Redis/Celery dispatch, and a checkpointed LangGraph validation workflow.

Phase 2 includes the provider-neutral workflow plus a live OpenAI Responses API adapter for structured generation and hosted web search. It stores research sources, fact-check results, strategies, versioned scripts, QC, and human decisions from the `Script Review` sheet tab.
Phase 7 routes all six modules through a checkpointed Main Graph while retaining the existing Redis/Celery outbox workers and human approval boundaries. `GET /webhooks/operations/metrics` exports aggregate workflow, queue, provider, token, latency, and estimated-cost metrics. See [the operations runbook](OPERATIONS.md) before deploying or restoring data.


See [the PHASE 2 guide](docs/phase-2/README.md) for its file map and workflow. The editable brand profile used by the Harness Context Layer is [app/harness/brand_profile.toml](app/harness/brand_profile.toml).

## Scope

Included: FastAPI, PostgreSQL, Redis/Celery, the initial data model, Apps Script intake, status history, outbox delivery, basic harness permissions, and a deterministic ideation graph.

Not included: video rendering, social publishing, analytics, and learning. Live AI processing requires a configured OpenAI API key and model, plus approved brand guidelines.

Phase 2 defaults to `CONTENT_INTELLIGENCE_MODE=disabled`, so no paid model calls happen accidentally. For real processing, set `CONTENT_INTELLIGENCE_MODE=live`, `OPENAI_API_KEY`, and `OPENAI_MODEL` in the local `.env`; choose a model enabled for the account that supports Responses, `web_search`, and Structured Outputs. The API key stays on the backend and is never stored in Sheets. OpenAI receives idea and brand data during live processing, and usage may incur charges. Requests set `store=false`; provider abuse-monitoring retention still follows the account's OpenAI data controls.

## Local setup with Docker Compose

1. Copy .env.example to .env.
2. Replace POSTGRES_PASSWORD with a local-only password, update both DATABASE_URL and DATABASE_URL_DOCKER with matching credentials (URL-encode reserved characters in the URLs), and set a long random WEBHOOK_SECRET. Keep .env untracked.
3. Install Docker Desktop / Docker Compose if not already available.
4. Start services with: docker compose up --build

Compose starts PostgreSQL on host port 5433 and Redis on 6380 to avoid the default PostgreSQL port already used by a local installation. It applies the Alembic migration and LangGraph checkpoint setup before starting the API, worker, and outbox relay.

Check http://localhost:8000/health/live, http://localhost:8000/health/ready, and http://localhost:8000/docs.

Stop services while keeping local data with: docker compose down

Remove local database and Redis volumes only when you intend to discard all local Phase 1 data: docker compose down -v

## Google Sheets setup

Use the headers in [Phase 0's sheet contract](docs/phase-0/04-google-sheets.md). Add the bound Apps Script files from integrations/google_sheets/ to the test spreadsheet. In Apps Script Project Settings, set Script Properties:

- PABRIK_API_URL: reachable HTTPS URL ending in /webhooks/ideas.
- PABRIK_WEBHOOK_SECRET: the same value as backend WEBHOOK_SECRET.

Run installPhase1EditTrigger once from the Apps Script editor and approve its scopes. It creates an edit trigger for READY rows and a one-minute status sync trigger that copies the final workflow status back to the sheet. A local API is not reachable from Google's servers without a secure tunnel or deployed HTTPS endpoint; do not expose an unauthenticated development server.

The trigger only handles a single edited status cell. The backend remains authoritative for persistence and idempotency.

For real processing, fill the OpenAI key and model in the local environment, set CONTENT_INTELLIGENCE_MODE=live, and complete app/harness/brand_profile.toml. Set approval.approved to true only after the required fields are complete and reviewed. The Harness Context Layer loads the approved profile and passes it to the Phase 2 agents. Rebuild/restart with docker compose up --build after changing the profile. Then change an IDEA_VALIDATED row to READY_FOR_INTELLIGENCE; the live workflow searches the web, generates structured research/strategy/script output, evaluates it, and waits for a human decision in Script Review. Model errors, missing research sources, or rejected QC stop the workflow for retry or manual review.

## Database commands

When running services inside Compose, migration and checkpoint setup run automatically. For a local host process, set DATABASE_URL and run:

    alembic upgrade head
    python -m app.db.setup_checkpoints

The database URL uses SQLAlchemy's postgresql+psycopg dialect. If a password contains URL-reserved characters, URL-encode it in DATABASE_URL and DATABASE_URL_DOCKER while keeping POSTGRES_PASSWORD unencoded.

## Tests

Create and activate a Python 3.12 virtual environment, install development dependencies, then run:

    python -m pip install -r requirements-dev.txt
    python -m pytest

The automated tests use an isolated in-memory SQLite database for intake and graph behavior. PostgreSQL checkpoint, Redis delivery, and live Google integration need the corresponding local services or a dedicated test account.

## Important contracts

- The webhook requires X-Webhook-Secret; an empty backend secret fails closed.
- `GET /webhooks/contents/{content_id}/status` uses the same secret and returns the current content/workflow status for the Sheets sync trigger.
- `POST /webhooks/contents/{content_id}/start-intelligence` queues Phase 2 for a validated content record.
- `GET /webhooks/scripts/reviews/pending` provides review-ready script versions; `POST /webhooks/scripts/{script_id}/review` records an idempotent, version-bound reviewer decision.
- The idempotency identity is spreadsheet ID + tab ID + row ID. Identical retries return existing IDs; changed data for an accepted row returns 409.
- Database UUIDs are distinct: content_ideas.id is the idea record, contents.id is the canonical Content ID, and LangGraph thread_id identifies a workflow run. The API response returns Content ID and workflow ID without reusing the sheet's Idea ID field name.
- The webhook commits the idea, content, workflow run, status history, and outbox event together. A separate relay sends committed work to Redis/Celery.
- Logs contain event metadata and error class names, not webhook headers, payload bodies, or database URLs.

## References

- [Phase 1 execution plan](docs/phase-1/README.md)
- [Technical Architecture Document](Pabrik_Konten_TAD.docx)
- [Project roadmap](Roadmap_AI_Powered_Content_Factory.md)
