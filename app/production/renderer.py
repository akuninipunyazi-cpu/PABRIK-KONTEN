from __future__ import annotations

import base64
import json
import os
import tempfile
from pathlib import Path

import httpx

from app.config.settings import Settings


def render_to_file(settings: Settings, plan: dict) -> tuple[Path, dict]:
    token = settings.video_renderer_token.get_secret_value() if settings.video_renderer_token else ""
    if not token:
        raise RuntimeError("VIDEO_RENDERER_TOKEN is required")
    if not settings.video_renderer_url.startswith(("http://", "https://")):
        raise RuntimeError("VIDEO_RENDERER_URL must be an HTTP(S) URL")
    temporary = tempfile.NamedTemporaryFile(prefix="pabrik-video-", suffix=".mp4", delete=False)
    output_path = Path(temporary.name)
    try:
        with temporary, httpx.stream(
            "POST",
            f"{settings.video_renderer_url.rstrip('/')}/render",
            json=plan,
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(900, connect=10),
        ) as response:
            response.raise_for_status()
            encoded = response.headers.get("x-render-metadata", "")
            if not encoded:
                raise RuntimeError("Video renderer did not return QC metadata")
            metadata = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
            for chunk in response.iter_bytes():
                temporary.write(chunk)
        if not output_path.is_file() or output_path.stat().st_size < 1024:
            raise RuntimeError("Video renderer returned an empty MP4")
        return output_path, metadata
    except Exception as exc:
        output_path.unlink(missing_ok=True)
        if isinstance(exc, RuntimeError):
            raise
        raise RuntimeError("Remotion video rendering failed") from exc


def remove_render_file(path: Path) -> None:
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
