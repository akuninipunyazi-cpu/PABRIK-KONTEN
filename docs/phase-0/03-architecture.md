# Initial Technical Architecture

## Design principles

- Start with a **modular monolith** so modules have clear ownership without early microservice overhead.
- FastAPI validates and accepts webhook requests. It should persist the idea and return promptly; long work belongs in a workflow/worker.
- PostgreSQL is the operational source of truth. UUIDs identify database ideas and contents; a content ID links scripts, assets, approvals, and publications.
- LangGraph manages workflow state, conditional routes, checkpoints, and approval pause/resume.
- Agents reason and draft outputs. Backend code performs deterministic API calls, persistence, rendering, and publishing.
- Object storage holds media. A job queue/worker choice must follow a PHASE 1 workload check; do not add Redis/Celery without a demonstrated need.

## Initial flow

```mermaid
flowchart LR
  U[Editor / Contributor] --> S[Google Sheets]
  S -->|Apps Script webhook| API[FastAPI]
  API --> DB[(PostgreSQL)]
  API --> Q[Job dispatch - PHASE 1 decision]
  Q --> G[LangGraph]
  G --> H[Harness: context, tools, permissions, model gateway]
  G --> DB
  G --> LLM[LLM provider - undecided]
  G --> R[Research tools]
  G --> TTS[ElevenLabs]
  G --> V[Remotion + FFmpeg]
  V --> OS[(Object storage)]
  G --> AP[Human approvals]
  AP --> D[One platform adapter]
  D --> SM[Social platform API]
  D --> DB
  DB -. later phases .-> AN[Analytics + Learning]
```

## PHASE 1 data boundary

The roadmap explicitly names `content_ideas`, `contents`, `scripts`, `content_assets`, and `publications` as initial tables. TAD also requires approval records, workflow status history, and workflow run/checkpoint tracking. PHASE 1 should therefore either add the supporting records then or record a concrete migration plan before implementing approvals and resumable workflows. See [PHASE 1 handoff](10-phase-1-handoff.md).

Use the TAD's identifiers consistently: `content_ideas.id` is the database idea UUID; `contents.id` is the database content UUID/Content ID. The sheet's `Idea ID` is an external reference, not a replacement for either UUID. `sheet_row_id` records the source row identity used for idempotency.

## MVP vs target architecture

MVP includes ideation intake, Content Intelligence, video production, human approvals, and distribution to one selected platform. Analytics, Learning, pgvector, extra platforms, and advanced dashboards remain future scope unless PHASE 0 validation shows a direct MVP dependency.

## Risks to resolve

1. Apps Script authentication and safe secret handling for the webhook.
2. Durable job dispatch for rendering and other long-running tasks.
3. LangGraph checkpoint persistence and retention; current PoC only uses in-memory checkpoints.
4. Remotion/FFmpeg runtime, licensing, output format, and render time.
5. Publish permissions and review requirements for the selected social platform.
6. LLM provider, cost, data retention, and processing location.
