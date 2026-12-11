# Handoff dan batas fase

## Input

- A `Content` record in `SCRIPT_APPROVED` state.
- A script whose `provider_mode` is `live`, status is `APPROVED`, and matching version has a human `APPROVED` record.
- Approved harness brand profile and live OpenAI, ElevenLabs, MinIO, and renderer configuration.

Mock-approved scripts, stale script versions, incomplete brand settings, and missing credentials are rejected before production is queued.

## Output

- Versioned production plan with AI-authored Remotion scene compositions.
- Per-scene MP3 voice-over and SRT subtitle assets.
- Final MP4, dimensions/frame rate/duration, and production QC report.
- Human video approval record and final `VIDEO_APPROVED` status.

Only `VIDEO_APPROVED` is eligible for a later Distribution Engine. PHASE 3 does not contain social-platform adapters, schedule or publish content, or claim that a video is public. The existing `docs/phase-2/04-handoff-ke-phase-3.md` describes the incoming script contract.
