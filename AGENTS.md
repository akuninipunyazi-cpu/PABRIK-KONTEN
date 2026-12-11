# Repository Guidelines

## Project Structure

The Python API and workflow code live in app/. Database models and Alembic migrations are in app/db/ and migrations/. Google Apps Script integration is under integrations/google_sheets/. Automated checks live in tests/; phase plans live in docs/.

## Development Commands

- docker compose up --build starts PostgreSQL, Redis, migrations, API, worker, and outbox relay.
- alembic upgrade head applies database migrations for a host-run API.
- python -m app.db.setup_checkpoints initializes LangGraph's PostgreSQL checkpoint tables.
- uvicorn app.main:app --reload runs the API locally.
- celery -A app.workers.celery_app:celery_app worker --loglevel=INFO starts a local worker.
- python -m pytest runs the automated checks.

## Style and Naming

Use Python 3.12, four-space indentation, type annotations, and snake_case for Python modules/functions. SQL table names are lowercase snake_case; stable database identifiers are UUIDs. Keep API schemas in app/schemas/, business rules in app/services/, and external integrations behind explicit adapters. Keep Apps Script functions in camelCase.

## Tests

Name tests test_*.py and test modules by behavior. Use isolated test data; do not point automated tests at a personal or shared database. Cover webhook authentication, payload validation, duplicate delivery, changed-row conflicts, workflow status, and permission denial.

## Security and Configuration

Never commit .env, API keys, webhook secrets, OAuth tokens, or personal content. Use .env.example for variable names only. Do not log request bodies, credentials, or full database URLs. Agents use least-privilege tools; publishing is unavailable in Phase 1.

## Workflow Boundaries

Keep Phase 1 deterministic: validate and track ideas, then hand off through LangGraph. Do not add research, script generation, rendering, publishing, analytics, or learning before the corresponding roadmap phase.
