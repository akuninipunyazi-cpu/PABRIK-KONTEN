from __future__ import annotations


def quality_check(plan: dict, metadata: dict) -> dict:
    findings: list[str] = []
    scenes = plan.get("scenes", [])
    width, height = plan.get("width"), plan.get("height")
    fps = plan.get("fps")
    duration = float(metadata.get("duration_seconds") or 0)
    if metadata.get("container") != "mp4":
        findings.append("Render output is not an MP4 container")
    if metadata.get("width") != width or metadata.get("height") != height:
        findings.append("Rendered resolution does not match the approved brand profile")
    if abs(float(metadata.get("fps") or 0) - float(fps or 0)) > 0.1:
        findings.append("Rendered frame rate does not match the production profile")
    if not metadata.get("has_audio"):
        findings.append("Rendered video has no audio stream")
    if duration < float(plan.get("min_duration_seconds") or 0):
        findings.append("Rendered video is shorter than the approved brand duration")
    if duration > float(plan.get("max_duration_seconds") or 0):
        findings.append("Rendered video is longer than the approved brand duration")
    if not scenes:
        findings.append("Production plan contains no scenes")
    for scene in scenes:
        if not scene.get("audio_storage_key") or not scene.get("subtitle_storage_key"):
            findings.append(f"Scene {scene.get('index', '?')} is missing audio or subtitle output")
        if not scene.get("subtitles"):
            findings.append(f"Scene {scene.get('index', '?')} has no timed subtitle segments")
    return {
        "passed": not findings,
        "findings": findings,
        "duration_seconds": duration,
        "width": metadata.get("width"),
        "height": metadata.get("height"),
        "fps": metadata.get("fps"),
        "has_audio": bool(metadata.get("has_audio")),
        "container": metadata.get("container"),
        "scene_count": len(scenes),
        "visual_source_policy": "ai_authored_remotion_composition",
    }
