# PHASE 1 Handoff and TAD Alignment

## Source check

No standalone PHASE 1 Markdown file was found in the repository during this pass. This handoff uses `PHASE 1 - Core Foundation & Harness Engineering` in `Roadmap_AI_Powered_Content_Factory.md` and cross-checks it against the TAD. If a separate PHASE 1 document exists elsewhere, compare it before PHASE 0 sign-off.

## Phase 1 scope from the roadmap

- Python/FastAPI backend, PostgreSQL database, and Docker development/deployment setup.
- Initial tables: `content_ideas`, `contents`, `scripts`, `content_assets`, and `publications`.
- Google Sheets + Apps Script webhook, validation, `content_id`, status update, and idempotency.
- Harness foundation: context/memory, tool registry, permissions, model gateway, logging/monitoring, and `AGENTS.md`.
- Basic LangGraph workflow that accepts state and stores checkpoints.
- Exit goal: a new sheet idea reaches the backend, is validated/persisted, and receives a clear processing status.

## TAD constraints that must carry into Phase 1

- `content_ideas` stores raw idea, category, audience, domain knowledge, source, sheet row identity, status, and creation time.
- `contents` links to an idea and holds content metadata/status. A database content UUID is the canonical Content ID.
- Prevent duplicate webhook processing with an idempotency key/unique constraint.
- Webhook authenticates callers, validates payload, persists and enqueues work; it must not run long tasks inside the request.
- Workflow status changes, runs, approvals, agent/tool activity, and errors need auditability. Plan support tables or a migration before implementation if the five roadmap tables do not cover these requirements.
- Keep API keys out of prompts. Enforce tool permissions in backend code, apply least privilege, and record tool calls.
- Use LangGraph checkpointing for resumable state; the local Phase 0 PoC used memory only and is not production persistence.
- Do not publish without explicit human approval.

## Identifier mapping

| Identifier | Meaning | Created/owned by |
|---|---|---|
| Sheet `Idea ID` | Human-readable source reference, e.g. `IDEA-001` | Contributor/team |
| `content_ideas.id` | Idea row UUID in PostgreSQL | Backend/database |
| `sheet_row_id` | Stable sheet/tab/row identity used for deduplication | Intake adapter |
| `contents.id` / Content ID | UUID linking downstream content records | Backend/database |
| `workflow_id` / LangGraph `thread_id` | A workflow execution/checkpoint identity | Workflow service |

Do not use the sheet's `Idea ID` as an idempotency key by itself; use the source row identity and enforce uniqueness in persistence.

## Phase 1 readiness gate

Before Phase 1 coding starts, approve the MVP platform and product inputs, make FastAPI/driver and Docker available in the project environment, expose the installed FFmpeg binary, configure PostgreSQL credentials securely, and finalize the sheet columns/status contract. Keep this handoff as the implementation checklist for the first foundation slice.
