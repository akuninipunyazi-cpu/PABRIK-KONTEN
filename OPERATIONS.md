# Operations Runbook

## Start and check services

Keep credentials in the ignored `.env` file or a secret manager. Start the Compose profile with `docker compose up -d --build`. The API is ready when `http://localhost:8000/health/ready` returns `200`; this checks PostgreSQL and Redis. The API container also uses that endpoint as its health check.

Use `docker compose ps` and `docker compose logs --tail=200 api worker outbox-relay migrate` to inspect service state. Logs contain identifiers, status, durations, and safe error classes. They do not include prompt text, content bodies, tokens, or database URLs.

## Workflow status and metrics

Use the authenticated status and review endpoints configured for Google Sheets. Operators can export aggregate workflow, render, publication, analytics-job, queue-age, provider, token, latency, and estimated-cost metrics from:

```text
GET /webhooks/operations/metrics?window_hours=168
X-Webhook-Secret: <WEBHOOK_SECRET>
```

Cost is reported as `null` unless both `OPENAI_INPUT_COST_PER_MILLION_USD` and `OPENAI_OUTPUT_COST_PER_MILLION_USD` are configured from the provider's current pricing. Metrics include identifiers and aggregates only; never add content text or credentials to diagnostic logs.

`CONTENT_INTELLIGENCE_PROVIDER` selects a registered Harness adapter. The repository currently registers OpenAI; `CONTENT_INTELLIGENCE_FALLBACK_PROVIDER` can name a second registered adapter and is used only after an adapter marks a request error retryable. An unknown provider fails closed at configuration time.

## Migrations and deployment

Compose runs `alembic upgrade head` and initializes LangGraph checkpoint tables in the one-shot `migrate` service before the API and workers start. For a host-run deployment, run `alembic upgrade head`, then `python -m app.db.setup_checkpoints`, and start the API, Celery worker, and outbox relay. Deploy the same application version to API, worker, and relay so event schema versions are understood consistently.

Back up PostgreSQL, including LangGraph checkpoint tables, and the MinIO bucket before upgrades. Preserve a tested restore point. Prefer a forward fix if a deployment has created new event/checkpoint data; `alembic downgrade -1` removes Phase 7 telemetry columns and outbox schema versions added by migration `0007_phase7_integration`.

## Recovery and manual review

Outbox dispatch is bounded and records terminal failures. Retry only after confirming the failed status and that no external publication is ambiguous. If a social platform accepted a request but its status cannot be verified, leave the publication in `MANUAL_REVIEW`; do not submit it again automatically. Review pending scripts and videos through their review endpoints, then resubmit a version-bound decision. Learning recommendations remain pending human review and do not alter brand settings automatically.

## Brand and platform boundaries

The current runtime has one configured brand profile. `DEFAULT_BRAND_ID` is supplied by backend configuration; Sheets rows and model output cannot select a brand. A different brand ID is denied until separate profile and authorization support is configured. Platform readiness reflects installed adapters and valid account permissions; the current publishing adapter is TikTok, while supported analytics adapters depend on their credentials and metric permissions. MCP remains optional; all current tools use the Harness Tool Registry and internal adapters.
