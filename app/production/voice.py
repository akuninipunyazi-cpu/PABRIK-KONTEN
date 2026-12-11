from __future__ import annotations

import base64
import re

import httpx

from app.config.settings import Settings


class ElevenLabsVoice:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.api_key = settings.elevenlabs_api_key.get_secret_value() if settings.elevenlabs_api_key else ""
        self.voice_id = (settings.elevenlabs_voice_id or "").strip()
        if not self.api_key or not self.voice_id:
            raise RuntimeError("ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID are required")

    def synthesize(self, text: str) -> tuple[bytes, list[dict], float]:
        endpoint = f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice_id}/with-timestamps"
        try:
            response = httpx.post(
                endpoint,
                params={"output_format": "mp3_44100_128"},
                headers={"xi-api-key": self.api_key, "Accept": "application/json"},
                json={
                    "text": text,
                    "model_id": self.settings.elevenlabs_model_id,
                    "voice_settings": {"stability": 0.5, "similarity_boost": 0.75},
                },
                timeout=self.settings.elevenlabs_timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
            audio = base64.b64decode(payload["audio_base64"], validate=True)
            alignment = payload.get("normalized_alignment") or payload.get("alignment")
            if not audio or not alignment:
                raise ValueError("ElevenLabs response is missing audio or character alignment")
            characters = alignment.get("characters", [])
            starts = alignment.get("character_start_times_seconds", [])
            ends = alignment.get("character_end_times_seconds", [])
            if not characters or len(characters) != len(starts) or len(starts) != len(ends):
                raise ValueError("ElevenLabs returned invalid character alignment")
            return audio, alignment, float(max(ends))
        except Exception as exc:
            raise RuntimeError("ElevenLabs voice generation failed") from exc


def aligned_subtitles(alignment: dict, fps: int) -> list[dict]:
    characters = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    text = "".join(characters)
    groups = []
    current = []
    current_start = None
    current_end = None
    for match in re.finditer(r"\S+", text):
        word = match.group(0)
        if current and (len(" ".join(current)) + len(word) + 1 > 42 or len(current) >= 7):
            groups.append((" ".join(current), current_start, current_end))
            current = []
            current_start = None
        if current_start is None:
            current_start = starts[match.start()]
        current.append(word)
        current_end = ends[match.end() - 1]
        if word.endswith(('.', '!', '?', ':', ';')):
            groups.append((" ".join(current), current_start, current_end))
            current = []
            current_start = None
    if current:
        groups.append((" ".join(current), current_start, current_end))
    return [
        {
            "start_frame": max(0, int(float(start) * fps)),
            "end_frame": max(1, int(float(end) * fps) + 1),
            "text": caption,
        }
        for caption, start, end in groups
        if caption and start is not None and end is not None
    ]


def to_srt(alignment: dict) -> str:
    characters = alignment["characters"]
    starts = alignment["character_start_times_seconds"]
    ends = alignment["character_end_times_seconds"]
    text = "".join(characters)
    words = list(re.finditer(r"\S+", text))
    groups = [words[index:index + 7] for index in range(0, len(words), 7)]

    def timestamp(seconds: float) -> str:
        milliseconds = max(0, round(seconds * 1000))
        hours, remainder = divmod(milliseconds, 3_600_000)
        minutes, remainder = divmod(remainder, 60_000)
        seconds_part, millis = divmod(remainder, 1000)
        return f"{hours:02}:{minutes:02}:{seconds_part:02},{millis:03}"

    lines = []
    for number, group in enumerate(groups, 1):
        first, last = group[0], group[-1]
        caption = " ".join(item.group(0) for item in group)
        lines.extend(
            [str(number), f"{timestamp(starts[first.start()])} --> {timestamp(ends[last.end() - 1])}", caption, ""]
        )
    return "\n".join(lines)
