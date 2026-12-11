# Arsitektur PHASE 3

```mermaid
flowchart LR
  A[Google Sheets: READY_FOR_PRODUCTION] --> B[FastAPI + webhook auth]
  B --> C[PostgreSQL outbox]
  C --> D[Redis / Celery]
  D --> E[LangGraph production]
  E --> F[AI authors Remotion scenes]
  E --> G[ElevenLabs per-scene voice]
  E --> H[MinIO audio + subtitles]
  E --> I[Remotion renderer + FFmpeg]
  I --> H
  E --> J[Automated video QC]
  J --> K[Google Sheets: Video Review]
  K --> L[VIDEO_APPROVED]
```

| Area | Runtime location | Responsibility |
|---|---|---|
| API | `app/api/production.py` | Start production, list pending previews, accept review decisions |
| Production workflow | `app/graphs/production.py` | Plan → voice/subtitles → render → QC |
| Adapters | `app/production/` | AI composition authoring, permissioned Remotion validation/render tools, ElevenLabs, S3-compatible storage and QC |
| Persistence | `app/services/production.py`, `app/db/models.py` | Versioned plans/renders, status history, assets and approval audit |
| Worker | `app/workers/production_tasks.py` | Retryable asynchronous production jobs |
| Renderer | `video-renderer/` | Remotion scene composition, MP4 encoding and FFprobe metadata |
| Review | `integrations/google_sheets/Code.gs` | `Video Review` tab, preview link, approval and revision feedback |
| Schema | `migrations/versions/0003_production_engine.py` | Production plan, render and video approval tables |

The AI authors the visual composition for every scene through a typed Remotion scene specification: it chooses palette, background, text and shape placement, animation, and transition. The Remotion component renders that specification and handles timing, subtitles, audio, and encoding. The schema restricts primitives, colors, positions, and motion; model-generated JSX is never evaluated. Narration remains copied from the approved script, and the renderer does not fetch stock media or external image assets.
