# Workflow, status, dan review

1. Reviewer sets the idea row status to `READY_FOR_PRODUCTION` after its content status is `SCRIPT_APPROVED`.
2. `POST /webhooks/contents/{content_id}/start-production` verifies the live provider marker, exact approved script version, human approval record, brand readiness and production configuration. It records a render and outbox event in one transaction.
3. Celery runs a LangGraph workflow. The AI authors one complete Remotion scene composition per beat: visual hierarchy, positioned text and shapes, palette, entrance motion, and scene transition. A permissioned harness tool validates the typed composition; approved narration and source references stay unchanged.
4. ElevenLabs creates one audio file per scene and character-aligned subtitle cues. Audio and SRT files are saved to MinIO and tracked as `content_assets`.
5. The Remotion service interprets the AI-authored composition spec, animates its allowed visual primitives, overlays subtitles, mixes scene audio, and encodes MP4 with FFmpeg. Model output is constrained data, not executable JSX.
6. FFprobe metadata and scene assets are checked against profile dimensions, frame rate, duration, audio, and subtitle requirements. A failed check goes to `MANUAL_REVIEW`.
7. Passing renders move to `WAITING_VIDEO_APPROVAL`. Apps Script displays a temporary preview URL in `Video Review`.
8. `APPROVED` sets content to `VIDEO_APPROVED`. `REVISION_REQUESTED` queues a new render version with feedback; at most two revisions are queued. `REJECTED` or an exhausted revision limit goes to `MANUAL_REVIEW`.

Active statuses: `PRODUCTION_QUEUED`, `PRODUCTION_PLANNING`, `VOICE_GENERATING`, `RENDERING`, `VIDEO_QC`. Human decisions are stored in `video_approvals` with a unique submission key. Render status history and content/workflow history are recorded separately.

The signed preview URL expires after `VIDEO_PREVIEW_TTL_SECONDS` (default seven days). The sheet refreshes the URL while the render remains pending review.
