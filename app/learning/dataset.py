from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import AnalyticsSnapshot, Content, ContentIdea, Publication, Script, VideoRender


def _platform_key(platform: str) -> str:
    key = platform.strip().upper()
    return {
        "TIKTOK_REELS": "TIKTOK",
        "INSTAGRAM_REELS": "INSTAGRAM",
        "YOUTUBE_SHORTS": "YOUTUBE",
        "FACEBOOK_REELS": "FACEBOOK",
    }.get(key, key)


def _is_mock_or_test(
    publication: Publication,
    snapshot: AnalyticsSnapshot,
    script_content: dict[str, Any],
) -> bool:
    publication_metadata = publication.metadata_snapshot or {}
    provider_metadata = snapshot.provider_metadata or {}
    if any(publication_metadata.get(key) is True for key in ("is_test", "is_mock")):
        return True
    if any(provider_metadata.get(key) is True for key in ("is_test", "is_mock")):
        return True
    if str(script_content.get("provider_mode", "")).strip().lower() in {"mock", "test"}:
        return True
    provider = str(provider_metadata.get("provider", "")).strip().lower()
    return provider in {"mock", "test", "fixture"}


def load_7d_dataset(
    session: Session,
    *,
    period_start: datetime | None,
    period_end: datetime,
) -> dict[str, Any]:
    statement = (
        select(Publication, Content, ContentIdea, AnalyticsSnapshot, VideoRender)
        .join(Content, Content.id == Publication.content_id)
        .join(ContentIdea, ContentIdea.id == Content.idea_id)
        .outerjoin(
            AnalyticsSnapshot,
            and_(
                AnalyticsSnapshot.publication_id == Publication.id,
                AnalyticsSnapshot.snapshot_stage == "7D",
            ),
        )
        .outerjoin(VideoRender, VideoRender.id == Publication.render_id)
        .where(
            Publication.status == "PUBLISHED",
            Publication.published_at.is_not(None),
            Publication.published_at <= period_end,
        )
        .order_by(Publication.published_at, Publication.id)
    )
    if period_start is not None:
        statement = statement.where(Publication.published_at >= period_start)

    rows = session.execute(statement).all()
    content_ids = {content.id for _, content, _, _, _ in rows}
    scripts_by_id: dict[UUID, Script] = {}
    scripts_by_content: dict[UUID, list[Script]] = defaultdict(list)
    if content_ids:
        scripts = session.scalars(
            select(Script)
            .where(Script.content_id.in_(content_ids))
            .order_by(Script.content_id, Script.version.desc())
        ).all()
        for script in scripts:
            scripts_by_id[script.id] = script
            scripts_by_content[script.content_id].append(script)

    datasets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    excluded: dict[str, Counter[str]] = defaultdict(Counter)

    for publication, content, idea, snapshot, render in rows:
        platform = _platform_key(publication.platform)
        script = scripts_by_id.get(render.script_id) if render is not None else None
        if (
            script is not None
            and publication.published_at is not None
            and script.created_at > publication.published_at
        ):
            script = None
        if script is None and publication.published_at is not None:
            script = next(
                (
                    candidate for candidate in scripts_by_content.get(content.id, [])
                    if candidate.created_at <= publication.published_at
                ),
                None,
            )
        script_content = script.structured_content or {} if script is not None else {}
        if snapshot is None:
            excluded[platform]["missing_7d_snapshot"] += 1
            continue
        if snapshot.status != "SUCCEEDED":
            excluded[platform]["incomplete_7d_snapshot"] += 1
            continue
        if snapshot.views is None:
            excluded[platform]["missing_7d_views"] += 1
            continue
        if _is_mock_or_test(publication, snapshot, script_content):
            excluded[platform]["test_or_mock_record"] += 1
            continue

        published_at = publication.published_at
        if published_at is None:
            excluded[platform]["missing_published_at"] += 1
            continue

        metadata = snapshot.provider_metadata or {}
        datasets[platform].append(
            {
                "publication_id": str(publication.id),
                "content_id": str(content.id),
                "source_learning_recommendation_id": (
                    idea.sheet_row_id.removeprefix("learning-recommendation:")
                    if idea.sheet_row_id.startswith("learning-recommendation:")
                    else None
                ),
                "published_at": published_at.isoformat(),
                "category": (idea.category or "").strip(),
                "format": (content.format or "").strip(),
                "hook_type": _classify_hook(str(script_content.get("hook") or "")),
                "duration_seconds": content.duration,
                "target_audience": (idea.target_audience or "").strip(),
                "views": int(snapshot.views),
                "likes": snapshot.likes,
                "comments": snapshot.comments,
                "shares": snapshot.shares,
                "saves": snapshot.saves,
                "watch_time_ms": snapshot.watch_time_ms,
                "average_watch_time_ms": snapshot.average_watch_time_ms,
                "engagement_rate_internal": snapshot.engagement_rate_internal,
                "provider": metadata.get("provider"),
                "provider_fields": metadata.get("provider_fields", []),
                "metric_definitions": metadata.get("metric_definitions", {}),
            }
        )

    all_platforms = set(datasets) | set(excluded)
    return {
        "datasets": {platform: datasets[platform] for platform in sorted(all_platforms)},
        "eligible_counts": {platform: len(datasets[platform]) for platform in sorted(all_platforms)},
        "excluded_by_platform": {
            platform: dict(excluded[platform]) for platform in sorted(all_platforms)
        },
        "source_count": len(rows),
    }


def _classify_hook(text: str) -> str:
    hook = text.strip().lower()
    if not hook:
        return "unknown"
    if "?" in hook or hook.startswith(("apa ", "mengapa ", "kenapa ", "tahukah")):
        return "question"
    if any(token in hook for token in ("mitos", "benarkah", "faktanya", "ternyata")):
        return "myth_or_reveal"
    if any(token in hook for token in ("%", "persen", "angka", "data menunjukkan")) or any(
        char.isdigit() for char in hook
    ):
        return "statistic"
    if any(token in hook for token in ("bayangkan", "pernah", "suatu hari", "cerita")):
        return "story"
    return "direct_statement"
