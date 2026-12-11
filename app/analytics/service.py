from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.db.models import (
    AnalyticsAccount,
    AnalyticsCollectionJob,
    AnalyticsSnapshot,
    Content,
    ContentIdea,
    OutboxEvent,
    Publication,
    TikTokAccount,
)
from app.db.session import SessionLocal
from app.distribution.security import encrypt_token
from app.analytics.providers import AnalyticsProviderError, configured_platforms, fetch_metrics


STAGES: dict[str, timedelta] = {
    "1H": timedelta(hours=1),
    "24H": timedelta(hours=24),
    "3D": timedelta(days=3),
    "7D": timedelta(days=7),
}
WAITING_STATUSES = {"WAITING_FOR_PUBLICATION_ID", "NOT_CONFIGURED", "RETRY_WAIT"}


def configured_stages(settings: Settings) -> dict[str, timedelta]:
    selected = [part.strip().upper() for part in settings.analytics_snapshot_stages.split(",") if part.strip()]
    invalid = set(selected) - STAGES.keys()
    if invalid or not selected:
        raise ValueError("ANALYTICS_SNAPSHOT_STAGES must contain 1h, 24h, 3d, and/or 7d")
    return {stage: STAGES[stage] for stage in selected}


def _platform_key(platform: str) -> str:
    key = platform.upper()
    if key in {"TIKTOK", "TIKTOK_REELS"}:
        return "TIKTOK"
    if key in {"INSTAGRAM", "INSTAGRAM_REELS"}:
        return "INSTAGRAM"
    if key in {"YOUTUBE", "YOUTUBE_SHORTS"}:
        return "YOUTUBE"
    if key in {"FACEBOOK", "FACEBOOK_REELS"}:
        return "FACEBOOK"
    return key


def _platform_ready(platform: str, settings: Settings, available: set[str]) -> bool:
    return _platform_key(platform) in available


def _can_fetch(publication: Publication, settings: Settings, available: set[str]) -> tuple[bool, str | None]:
    if not publication.platform_post_id:
        return False, "WAITING_FOR_PUBLICATION_ID"
    if not _platform_ready(publication.platform, settings, available):
        return False, "NOT_CONFIGURED"
    return True, None


def schedule_due_jobs(session: Session, now: datetime, settings: Settings) -> int:
    if settings.analytics_mode != "live":
        return 0
    stages = configured_stages(settings)
    available = configured_platforms(settings)
    due_or_recoverable = []
    for stage, offset in stages.items():
        matching_job = exists(select(AnalyticsCollectionJob.id).where(
            AnalyticsCollectionJob.publication_id == Publication.id,
            AnalyticsCollectionJob.snapshot_stage == stage,
        ))
        due_or_recoverable.append(and_(
            Publication.published_at <= now - offset,
            ~matching_job,
        ))
    due_or_recoverable.append(exists(select(AnalyticsCollectionJob.id).where(
        AnalyticsCollectionJob.publication_id == Publication.id,
        or_(
            and_(AnalyticsCollectionJob.status.in_(WAITING_STATUSES),
                 or_(AnalyticsCollectionJob.next_attempt_at.is_(None), AnalyticsCollectionJob.next_attempt_at <= now)),
            and_(AnalyticsCollectionJob.status == "RUNNING",
                 AnalyticsCollectionJob.started_at <= now - timedelta(minutes=20)),
        ),
    )))
    publications = session.scalars(
        select(Publication)
        .where(
            Publication.status == "PUBLISHED",
            Publication.published_at.is_not(None),
            or_(*due_or_recoverable),
        )
        .order_by(Publication.published_at)
        .limit(settings.analytics_sync_batch_size)
    ).all()
    queued = 0
    for publication in publications:
        published_at = publication.published_at
        if published_at is None:
            continue
        if published_at.tzinfo is None:
            published_at = published_at.replace(tzinfo=timezone.utc)
        for stage, offset in stages.items():
            due_at = published_at + offset
            if due_at > now:
                continue
            stmt = pg_insert(AnalyticsCollectionJob).values(
                id=uuid4(), publication_id=publication.id, snapshot_stage=stage,
                scheduled_for=due_at, status="PENDING", attempt_count=0,
            ).on_conflict_do_nothing(
                constraint="uq_analytics_jobs_publication_stage"
            ).returning(AnalyticsCollectionJob.id)
            session.scalar(stmt)
            job = session.scalar(select(AnalyticsCollectionJob).where(
                AnalyticsCollectionJob.publication_id == publication.id,
                AnalyticsCollectionJob.snapshot_stage == stage,
            ).with_for_update())
            if job is None:
                continue
            can_fetch, missing_reason = _can_fetch(publication, settings, available)
            if job.status == "PENDING":
                if not can_fetch:
                    job.status = missing_reason or "NOT_CONFIGURED"
                    job.last_error_code = missing_reason
                    job.next_attempt_at = now + timedelta(minutes=5)
                    continue
                _enqueue(session, job, now)
                queued += 1
            elif job.status in WAITING_STATUSES and (job.next_attempt_at is None or job.next_attempt_at <= now):
                if not can_fetch:
                    job.status = missing_reason or "NOT_CONFIGURED"
                    job.last_error_code = missing_reason
                    job.next_attempt_at = now + timedelta(minutes=5)
                    continue
                job.status = "QUEUED"
                job.last_error_code = None
                job.next_attempt_at = None
                _outbox_job(session, job, now)
                queued += 1
            elif job.status == "RUNNING" and job.started_at and job.started_at <= now - timedelta(minutes=20):
                job.status = "RETRY_WAIT"
                job.last_error_code = "ANALYTICS_WORKER_STALLED"
                job.next_attempt_at = now
    return queued


def _outbox_job(session: Session, job: AnalyticsCollectionJob, now: datetime) -> None:
    session.add(OutboxEvent(
        topic="analytics.snapshot.requested",
        aggregate_id=job.id,
        event_payload={"job_id": str(job.id)},
        status="PENDING",
        available_at=now,
    ))


def _enqueue(session: Session, job: AnalyticsCollectionJob, now: datetime) -> None:
    job.status = "QUEUED"
    job.last_error_code = None
    job.next_attempt_at = None
    _outbox_job(session, job, now)


def claim_job(job_id: UUID) -> bool:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        job = session.scalar(select(AnalyticsCollectionJob).where(
            AnalyticsCollectionJob.id == job_id
        ).with_for_update())
        if job is None or job.status != "QUEUED":
            return False
        job.status = "RUNNING"
        job.started_at = now
        job.completed_at = None
        return True


def load_job_publication(job_id: UUID) -> tuple[AnalyticsCollectionJob, Publication]:
    with SessionLocal() as session:
        job = session.get(AnalyticsCollectionJob, job_id)
        if job is None:
            raise AnalyticsProviderError("ANALYTICS_JOB_NOT_FOUND")
        publication = session.get(Publication, job.publication_id)
        if publication is None:
            raise AnalyticsProviderError("ANALYTICS_PUBLICATION_NOT_FOUND")
        session.expunge(job)
        session.expunge(publication)
        return job, publication


def persist_snapshot(job_id: UUID, result: Any) -> str:
    now = datetime.now(timezone.utc)
    metrics = result.metrics
    status = "SUCCEEDED" if all(metrics.get(key) is not None for key in ("views", "likes", "comments", "shares")) else "PARTIAL"
    with SessionLocal.begin() as session:
        job = session.scalar(select(AnalyticsCollectionJob).where(
            AnalyticsCollectionJob.id == job_id
        ).with_for_update())
        if job is None:
            raise AnalyticsProviderError("ANALYTICS_JOB_NOT_FOUND")
        snapshot = session.scalar(select(AnalyticsSnapshot).where(
            AnalyticsSnapshot.publication_id == job.publication_id,
            AnalyticsSnapshot.snapshot_stage == job.snapshot_stage,
        ).with_for_update())
        if snapshot is None:
            snapshot = AnalyticsSnapshot(
                publication_id=job.publication_id,
                collection_job_id=job.id,
                snapshot_stage=job.snapshot_stage,
                captured_at=now,
                status=status,
                provider_metadata={},
            )
            session.add(snapshot)
        snapshot.captured_at = now
        snapshot.status = status
        for key in (
            "views", "likes", "comments", "shares", "saves", "watch_time_ms",
            "average_watch_time_ms", "audience_retention", "engagement_rate_internal",
        ):
            setattr(snapshot, key, metrics.get(key))
        snapshot.provider_metadata = dict(result.metadata)
        job.status = status
        job.last_error_code = None
        job.next_attempt_at = None
        job.completed_at = now
        return status


def fail_job(job_id: UUID, error: AnalyticsProviderError, settings: Settings) -> str:
    now = datetime.now(timezone.utc)
    with SessionLocal.begin() as session:
        job = session.scalar(select(AnalyticsCollectionJob).where(
            AnalyticsCollectionJob.id == job_id
        ).with_for_update())
        if job is None:
            return "FAILED"
        job.attempt_count += 1
        job.last_error_code = error.code[:120]
        job.started_at = None
        job.completed_at = None
        if error.reauth or "NOT_CONFIGURED" in error.code or "REAUTH_REQUIRED" in error.code:
            job.status = "NOT_CONFIGURED"
            job.next_attempt_at = now + timedelta(minutes=5)
            if error.reauth:
                publication = session.get(Publication, job.publication_id)
                if publication is not None:
                    platform = _platform_key(publication.platform)
                    if platform == "TIKTOK":
                        account = session.scalar(select(TikTokAccount).limit(1).with_for_update())
                    else:
                        account = session.scalar(select(AnalyticsAccount).where(
                            AnalyticsAccount.platform == platform
                        ).order_by(AnalyticsAccount.created_at).limit(1).with_for_update())
                    if account is not None:
                        account.status = "REAUTH_REQUIRED"
        elif error.code in {"WAITING_FOR_PUBLICATION_ID"}:
            job.status = "WAITING_FOR_PUBLICATION_ID"
            job.next_attempt_at = now + timedelta(minutes=5)
        elif error.retryable and job.attempt_count < settings.analytics_retry_max_attempts:
            base = settings.analytics_retry_base_seconds * (2 ** min(job.attempt_count - 1, 8))
            delay = base + random.randint(0, max(1, base // 4))
            job.status = "RETRY_WAIT"
            job.next_attempt_at = now + timedelta(seconds=delay)
        elif error.code in {"ANALYTICS_PLATFORM_UNSUPPORTED", "INSTAGRAM_INSIGHTS_UNAVAILABLE", "FACEBOOK_INSIGHTS_UNAVAILABLE"}:
            job.status = "UNAVAILABLE"
            job.next_attempt_at = None
            job.completed_at = now
        else:
            job.status = "FAILED"
            job.next_attempt_at = None
            job.completed_at = now
        return job.status


def upsert_account(
    session: Session, *, platform: str, account_id: str, display_name: str | None,
    access_token: str, refresh_token: str | None, token_expires_at: datetime | None,
    scopes: list[str], metadata: dict[str, Any], settings: Settings,
) -> AnalyticsAccount:
    platform = _platform_key(platform)
    if platform not in {"INSTAGRAM", "YOUTUBE", "FACEBOOK"}:
        raise ValueError("TikTok analytics uses its existing TikTok OAuth connection")
    row = session.scalar(select(AnalyticsAccount).where(
        AnalyticsAccount.platform == platform,
        AnalyticsAccount.account_id == account_id,
    ).with_for_update())
    if row is None:
        row = AnalyticsAccount(platform=platform, account_id=account_id)
        session.add(row)
    row.display_name = (display_name or "")[:240] or None
    row.access_token_ciphertext = encrypt_token(settings, access_token)
    row.refresh_token_ciphertext = encrypt_token(settings, refresh_token) if refresh_token else None
    row.token_expires_at = token_expires_at
    row.scopes = [scope[:120] for scope in scopes]
    row.account_metadata = metadata
    row.status = "CONNECTED"
    return row


def list_accounts(session: Session) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    for row in session.scalars(select(AnalyticsAccount).order_by(AnalyticsAccount.platform, AnalyticsAccount.created_at)):
        output.append({
            "platform": row.platform, "account_id": row.account_id,
            "display_name": row.display_name, "status": row.status,
            "token_expires_at": row.token_expires_at, "scopes": row.scopes or [],
        })
    for row in session.scalars(select(TikTokAccount)):
        output.append({
            "platform": "TIKTOK", "account_id": row.open_id,
            "display_name": row.display_name, "status": row.status,
            "token_expires_at": row.access_token_expires_at, "scopes": row.scopes or [],
        })
    return output


def dashboard_data(session: Session) -> dict[str, Any]:
    rows = session.execute(
        select(Publication, ContentIdea.category, Content.format, Content.duration)
        .join(Content, Content.id == Publication.content_id)
        .join(ContentIdea, ContentIdea.id == Content.idea_id)
        .where(Publication.status == "PUBLISHED")
        .order_by(Publication.published_at.desc())
        .limit(5000)
    ).all()
    snapshots = session.scalars(
        select(AnalyticsSnapshot).order_by(AnalyticsSnapshot.captured_at.desc()).limit(25000)
    ).all()
    latest_by_publication: dict[UUID, AnalyticsSnapshot] = {}
    by_stage: dict[tuple[UUID, str], AnalyticsSnapshot] = {}
    for snap in snapshots:
        latest_by_publication.setdefault(snap.publication_id, snap)
        by_stage.setdefault((snap.publication_id, snap.snapshot_stage), snap)
    enriched: list[dict[str, Any]] = []
    for publication, category, fmt, duration in rows:
        snapshot = latest_by_publication.get(publication.id)
        enriched.append({
            "publication_id": str(publication.id), "content_id": str(publication.content_id),
            "platform": publication.platform, "publication_url": publication.publication_url,
            "published_at": publication.published_at, "category": category,
            "format": fmt, "duration_seconds": duration, "snapshot": snapshot,
        })
    with_metrics = [item for item in enriched if item["snapshot"] is not None]
    views_values = [item["snapshot"].views for item in with_metrics if item["snapshot"].views is not None]
    engagements = [
        item["snapshot"].likes + item["snapshot"].comments + item["snapshot"].shares
        for item in with_metrics
        if all(getattr(item["snapshot"], key) is not None for key in ("likes", "comments", "shares"))
    ]
    complete_rates = [item["snapshot"].engagement_rate_internal for item in with_metrics
                      if item["snapshot"].engagement_rate_internal is not None]
    by_platform: dict[str, dict[str, Any]] = {}
    by_category: dict[str, dict[str, Any]] = {}
    top = []
    for item in enriched:
        groups = (
            (by_platform, item["platform"]),
            (by_category, item["category"] or "Uncategorized"),
        )
        for group, key in groups:
            aggregate = group.setdefault(key, {"publications": 0, "views": 0, "views_available": 0, "engagement": 0, "engagement_available": 0})
            aggregate["publications"] += 1
        snap = item["snapshot"]
        if snap is None:
            continue
        for group, key in groups:
            aggregate = group[key]
            if snap.views is not None:
                aggregate["views"] += snap.views
                aggregate["views_available"] += 1
            if all(getattr(snap, field) is not None for field in ("likes", "comments", "shares")):
                aggregate["engagement"] += snap.likes + snap.comments + snap.shares
                aggregate["engagement_available"] += 1
        top.append({
            "content_id": item["content_id"], "platform": item["platform"],
            "category": item["category"], "publication_url": item["publication_url"],
            "views": snap.views, "likes": snap.likes, "comments": snap.comments,
            "shares": snap.shares, "engagement_rate_internal": snap.engagement_rate_internal,
            "snapshot_stage": snap.snapshot_stage,
        })
    stages: dict[str, dict[str, Any]] = {}
    for (publication_id, stage), snap in by_stage.items():
        aggregate = stages.setdefault(stage, {"publications": 0, "views": 0, "views_available": 0})
        aggregate["publications"] += 1
        if snap.views is not None:
            aggregate["views"] += snap.views
            aggregate["views_available"] += 1
    top_by_views = sorted((item for item in top if item["views"] is not None), key=lambda x: x["views"], reverse=True)[:10]
    top_by_engagement = sorted((item for item in top if item["engagement_rate_internal"] is not None), key=lambda x: x["engagement_rate_internal"], reverse=True)[:10]
    return {
        "generated_at": datetime.now(timezone.utc),
        "summary": {
            "published_count": len(enriched), "views_total": sum(views_values) if views_values else None,
            "views_publications_available": len(views_values),
            "engagement_total": sum(engagements) if engagements else None,
            "engagement_publications_available": len(engagements),
            "engagement_rate_internal_average": sum(complete_rates) / len(complete_rates) if complete_rates else None,
        },
        "per_platform": [
            {"platform": key, **value,
             "views": value["views"] if value["views_available"] else None,
             "engagement": value["engagement"] if value["engagement_available"] else None}
            for key, value in sorted(by_platform.items())
        ],
        "by_category": [
            {"category": key, **value,
             "views": value["views"] if value["views_available"] else None,
             "engagement": value["engagement"] if value["engagement_available"] else None}
            for key, value in sorted(by_category.items())
        ],
        "snapshot_trends": [
            {"stage": key, **value, "views": value["views"] if value["views_available"] else None}
            for key, value in sorted(stages.items(), key=lambda item: list(STAGES).index(item[0]))
        ],
        "top_by_views": top_by_views,
        "top_by_engagement_rate_internal": top_by_engagement,
    }


def detail_rows(session: Session, limit: int = 1000) -> list[dict[str, Any]]:
    publications = session.execute(
        select(Publication, ContentIdea.category, Content.format, Content.duration)
        .join(Content, Content.id == Publication.content_id)
        .join(ContentIdea, ContentIdea.id == Content.idea_id)
        .where(Publication.status == "PUBLISHED")
        .order_by(Publication.published_at.desc())
        .limit(min((limit + len(STAGES) - 1) // len(STAGES), 5000))
    ).all()
    publication_ids = [publication.id for publication, _, _, _ in publications]
    jobs_by_publication: dict[UUID, dict[str, AnalyticsCollectionJob]] = {}
    for job in session.scalars(select(AnalyticsCollectionJob).where(
        AnalyticsCollectionJob.publication_id.in_(publication_ids)
    )):
        jobs_by_publication.setdefault(job.publication_id, {})[job.snapshot_stage] = job
    snapshots_by_publication: dict[UUID, dict[str, AnalyticsSnapshot]] = {}
    for snapshot in session.scalars(select(AnalyticsSnapshot).where(
        AnalyticsSnapshot.publication_id.in_(publication_ids)
    )):
        snapshots_by_publication.setdefault(snapshot.publication_id, {})[snapshot.snapshot_stage] = snapshot
    output: list[dict[str, Any]] = []
    for publication, category, content_format, duration in publications:
        jobs_by_stage = jobs_by_publication.get(publication.id, {})
        snapshots = snapshots_by_publication.get(publication.id, {})
        for stage in STAGES:
            job = jobs_by_stage.get(stage)
            snap = snapshots.get(stage)
            due_at = publication.published_at + STAGES[stage] if publication.published_at else None
            default_status = "NOT_DUE" if due_at and due_at > datetime.now(timezone.utc) else "NOT_SCHEDULED"
            output.append({
                "content_id": str(publication.content_id),
                "publication_id": str(publication.id),
                "platform": publication.platform,
                "category": category,
                "format": content_format,
                "duration_seconds": duration,
                "platform_post_id": publication.platform_post_id,
                "publication_url": publication.publication_url,
                "published_at": publication.published_at,
                "snapshot_stage": stage,
                "scheduled_for": job.scheduled_for if job else due_at,
                "captured_at": snap.captured_at if snap else None,
                "status": snap.status if snap else (job.status if job else default_status),
                "views": snap.views if snap else None,
                "likes": snap.likes if snap else None,
                "comments": snap.comments if snap else None,
                "shares": snap.shares if snap else None,
                "saves": snap.saves if snap else None,
                "watch_time_ms": snap.watch_time_ms if snap else None,
                "average_watch_time_ms": snap.average_watch_time_ms if snap else None,
                "engagement_rate_internal": snap.engagement_rate_internal if snap else None,
                "provider": (snap.provider_metadata or {}).get("provider") if snap else None,
                "provider_fields": ", ".join((snap.provider_metadata or {}).get("provider_fields", [])) if snap else None,
                "metric_definitions": (snap.provider_metadata or {}).get("metric_definitions", {}) if snap else {},
                "audience_retention": snap.audience_retention if snap else None,
                "last_error_code": job.last_error_code if job else None,
                "attempt_count": job.attempt_count if job else 0,
            })
            if len(output) >= limit:
                return output
    return output
