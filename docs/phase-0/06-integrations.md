# Integration Inventory and Validation

This is a Phase 0 architecture review plus local checks. No external account credentials or publishing APIs were used.

| System | Role | Validation needed | Current finding |
|---|---|---|---|
| Google Sheets + Apps Script | Idea intake | `doPost`, payload, row identity, retry, authentication, sheet update | Not connected; Google access needed |
| FastAPI | Webhook/API | Request schema, quick response, validation and error contract | Not installed in the current Python environment |
| PostgreSQL | Operational data | Authenticated read/write, unique source-row key, migrations | PostgreSQL 17 service runs; local port 5432 accepts connections; SQL auth needs configured password |
| LangGraph | Stateful workflow | Checkpoint, approval pause, resume; then Postgres checkpointer | `langgraph` 1.2.25 installed; in-memory pause/resume PoC passed |
| LLM API / Model Gateway | Research and generation | Structured output, source grounding, cost, privacy, fallback | Provider/model not selected; account access needed |
| ElevenLabs | Voice generation | Synthetic text to audio, language quality, latency, cost | API key and approval needed |
| Remotion + FFmpeg | Video render | Synthetic sample, duration, audio/subtitle, runtime and license | Node.js 24.19.0 available; FFmpeg executable not found on PATH/common install paths |
| Social platform API | Publish; later analytics | OAuth, publish eligibility, review, rate limits, available metrics | First platform not selected; account and current API permissions needed |
| S3-compatible object storage | Media storage | Upload/download, access policy, region, retention, cost | Provider not selected |

## Current recommendations

- Use mock/stub integrations until the data and permission boundaries are approved.
- Do not send real content to a model provider before privacy and retention are reviewed.
- Select one platform after checking the intended account's publish permissions.
- Keep human approval before script, video, and publication actions.

## Official documentation reviewed

- [Google Apps Script web apps](https://developers.google.com/apps-script/guides/web) - web apps can receive POST through `doPost`; deployment identity affects access.
- [LangGraph checkpoint reference](https://langchain-ai.github.io/langgraph/reference/checkpoints/) - checkpoint savers include in-memory, SQLite, and PostgreSQL options; in-memory is intended for debugging/testing.
- [Remotion render](https://www.remotion.dev/docs/render) - video rendering can use the CLI or server-side API.
- [ElevenLabs text-to-speech](https://elevenlabs.io/docs/overview/capabilities/text-to-speech) - text-to-speech uses an API; usage must be included in cost validation.

Review platform-specific API documentation after the first platform is selected.
