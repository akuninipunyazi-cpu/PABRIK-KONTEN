# Konfigurasi dan operasi lokal

Copy `.env.example` to `.env`, then set local database values and webhook secret. Compose has local-only defaults for MinIO and the internal renderer token so earlier phases still start with production disabled. Replace those defaults with strong credentials before any shared deployment. Keep provider keys in `.env` only.

For real production, configure:

- `PRODUCTION_MODE=live`.
- `OPENAI_API_KEY` and `OPENAI_MODEL` for structured visual planning.
- `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE_ID`, and optionally `ELEVENLABS_MODEL_ID`.
- MinIO root and application credentials (`MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD`, `MINIO_ACCESS_KEY`, `MINIO_SECRET_KEY`). For the local Compose setup, use the same user/password for both pairs; create a restricted S3 user before a shared deployment.
- `MINIO_ENDPOINT=http://minio:9000` for containers. Set `MINIO_PUBLIC_ENDPOINT` to the HTTPS address a reviewer browser can reach when running outside one machine.
- `VIDEO_RENDERER_TOKEN`; Compose passes the same value only to API, worker, and the internal renderer service.
- Complete and approve the required identity, voice, content, and quality fields in `app/harness/brand_profile.toml`.

Start or update the stack with `docker compose up --build`. Compose runs Alembic migration `0003_production_engine`, PostgreSQL, Redis, MinIO, API, Celery worker, outbox relay, and the Remotion renderer. MinIO API and console are bound to localhost ports 9000 and 9001 in the local compose file.

Set the Apps Script property `PABRIK_API_URL` to the public HTTPS `/webhooks/ideas` endpoint and `PABRIK_WEBHOOK_SECRET` to the backend webhook secret. Run `installPhase1EditTrigger()` again if the edit trigger is not installed. The helper creates the review tab on its next one-minute status sync.

The current profile in the repository is incomplete. Live production correctly returns a configuration/readiness error until the brand owner fills and approves it. An empty or sample provider setup cannot generate a real video.
