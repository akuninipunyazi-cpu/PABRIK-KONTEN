from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config.settings import Settings
from app.config.settings import get_settings
from app.db.models import (
    Approval,
    Content,
    ContentAsset,
    ContentIdea,
    OutboxEvent,
    ProductionPlan,
    Script,
    StatusHistory,
    VideoApproval,
    VideoRender,
    WorkflowRun,
)
from app.db.session import SessionLocal
from app.harness.context import load_brand_context
from app.production.storage import ObjectStorage
from app.production.schemas import VideoReviewSubmission

ACTIVE_RENDER_STATUSES = {
    "PRODUCTION_QUEUED", "PRODUCTION_PLANNING", "VOICE_GENERATING", "RENDERING", "VIDEO_QC"
}


class ProductionConflict(Exception):
    pass


def _change_status(session: Session, render: VideoRender, status: str, *, actor: str) -> None:
    content = session.get(Content, render.content_id)
    if content is None:
        raise LookupError("Content record was not found")
    workflow = session.scalar(
        select(WorkflowRun).where(WorkflowRun.content_id == content.id)
        .order_by(WorkflowRun.created_at.desc()).limit(1)
    )
    idea = None
    if workflow is not None:
        idea = session.get(ContentIdea, workflow.idea_id)
    for entity_type, entity in (("video_render", render), ("content", content), ("content_idea", idea)):
        if entity is None:
            continue
        previous = entity.status
        if previous != status:
            entity.status = status
            session.add(StatusHistory(
                entity_type=entity_type, entity_id=entity.id, previous_status=previous,
                new_status=status, actor=actor,
                details={"render_id": str(render.id), "render_version": render.version},
            ))
    if workflow is not None:
        previous = workflow.status
        workflow.status = "COMPLETED" if status == "VIDEO_APPROVED" else status
        workflow.error_code = render.error_code
        workflow.lease_expires_at = None
        workflow.completed_at = (
            datetime.now(timezone.utc)
            if status in {"VIDEO_APPROVED", "MANUAL_REVIEW", "FAILED"}
            else None
        )
        if previous != workflow.status:
            session.add(StatusHistory(
                entity_type="workflow_run", entity_id=workflow.id,
                previous_status=previous, new_status=workflow.status, actor=actor,
                details={"content_status": status, "render_id": str(render.id)},
            ))


def queue_video_production(content_id: UUID, settings: Settings) -> dict:
    with SessionLocal.begin() as session:
        content = session.scalar(select(Content).where(Content.id == content_id).with_for_update())
        if content is None:
            raise LookupError("Content not found")
        existing = session.scalar(
            select(VideoRender).where(VideoRender.content_id == content_id)
            .order_by(VideoRender.version.desc()).limit(1)
        )
        if content.status in ACTIVE_RENDER_STATUSES | {"WAITING_VIDEO_APPROVAL", "VIDEO_APPROVED"}:
            if existing is not None:
                return {
                    "content_id": str(content_id), "render_id": str(existing.id),
                    "render_version": existing.version, "status": existing.status, "idempotent": True,
                }
        if content.status != "SCRIPT_APPROVED":
            raise ProductionConflict("Only live SCRIPT_APPROVED content can start Phase 3")
        script = session.scalar(
            select(Script).where(Script.content_id == content_id, Script.status == "APPROVED")
            .order_by(Script.version.desc()).limit(1).with_for_update()
        )
        if script is None or script.structured_content.get("provider_mode") != "live":
            raise ProductionConflict("A live approved script is required for production")
        approved = session.scalar(select(Approval).where(
            Approval.script_id == script.id,
            Approval.script_version == script.version,
            Approval.decision == "APPROVED",
        ).limit(1))
        if approved is None:
            raise ProductionConflict("The exact script version has no human approval record")
        workflow = session.scalar(
            select(WorkflowRun).where(WorkflowRun.content_id == content_id)
            .order_by(WorkflowRun.created_at.desc()).limit(1)
        )
        if workflow is None:
            raise LookupError("Content workflow was not found")
        current_version = session.scalar(
            select(func.max(VideoRender.version)).where(VideoRender.content_id == content_id)
        ) or 0
        render = VideoRender(
            id=uuid4(), content_id=content_id, script_id=script.id,
            script_version=script.version, version=current_version + 1,
            status="PRODUCTION_QUEUED",
        )
        session.add(render)
        session.add(StatusHistory(
            entity_type="video_render",
            entity_id=render.id,
            previous_status=None,
            new_status=render.status,
            actor="phase3_api",
            details={"script_id": str(script.id), "script_version": script.version},
        ))
        previous = content.status
        content.status = "PRODUCTION_QUEUED"
        session.add(StatusHistory(
            entity_type="content", entity_id=content.id, previous_status=previous,
            new_status=content.status, actor="phase3_api",
            details={"render_id": str(render.id), "script_id": str(script.id)},
        ))
        previous = workflow.status
        workflow.status = "PRODUCTION_QUEUED"
        workflow.error_code = None
        workflow.completed_at = None
        session.add(StatusHistory(
            entity_type="workflow_run", entity_id=workflow.id, previous_status=previous,
            new_status=workflow.status, actor="phase3_api",
            details={"render_id": str(render.id)},
        ))
        idea = session.get(ContentIdea, workflow.idea_id)
        if idea is not None:
            previous = idea.status
            idea.status = "PRODUCTION_QUEUED"
            session.add(StatusHistory(
                entity_type="content_idea", entity_id=idea.id, previous_status=previous,
                new_status=idea.status, actor="phase3_api",
                details={"render_id": str(render.id)},
            ))
        session.add(OutboxEvent(
            topic="content.production.requested", aggregate_id=render.id,
            event_payload={"render_id": str(render.id)}, status="PENDING",
            available_at=datetime.now(timezone.utc),
        ))
        return {
            "content_id": str(content_id), "render_id": str(render.id),
            "render_version": render.version, "status": render.status, "idempotent": False,
        }


def load_production_input(render_id: UUID) -> dict:
    with SessionLocal() as session:
        render = session.get(VideoRender, render_id)
        if render is None:
            raise LookupError("Video render was not found")
        script = session.get(Script, render.script_id)
        if script is None or script.status != "APPROVED":
            raise ProductionConflict("The approved script is no longer available")
        approval = session.scalar(select(Approval).where(
            Approval.script_id == script.id, Approval.script_version == render.script_version,
            Approval.decision == "APPROVED",
        ).limit(1))
        if approval is None or script.structured_content.get("provider_mode") != "live":
            raise ProductionConflict("Production requires the exact live script version approved by a reviewer")
        brand = load_brand_context()
        if not brand.ready:
            raise ProductionConflict("Approved core brand profile fields are incomplete")
        workflow = session.scalar(
            select(WorkflowRun)
            .where(WorkflowRun.content_id == render.content_id)
            .order_by(WorkflowRun.created_at.desc())
            .limit(1)
        )
        if workflow is None:
            raise LookupError("Content workflow was not found")
        return {
            "render_id": str(render.id), "content_id": str(render.content_id),
            "workflow_id": str(workflow.id), "brand_id": brand.brand_id,
            "script_id": str(script.id), "script_version": script.version,
            "render_version": render.version, "script": script.structured_content,
            "reviewer_feedback": render.revision_feedback,
            "brand": {
                "brand_name": brand.brand_name, "mission": brand.mission, "niche": brand.niche,
                "language": brand.language, "persona": brand.persona, "tone": brand.tone,
                "target_audience": brand.target_audience, "storytelling": brand.storytelling,
                "avoid": brand.avoid, "content_objective": brand.content_objective,
                "preferred_format": brand.preferred_format,
                "minimum_duration_seconds": brand.minimum_duration_seconds,
                "target_duration_seconds": brand.target_duration_seconds,
                "aspect_ratio": brand.aspect_ratio, "resolution_width": brand.resolution_width,
                "resolution_height": brand.resolution_height, "cta_guidance": brand.cta_guidance,
                "citation_policy": brand.citation_policy, "asset_rights": brand.asset_rights,
                "quality_rubric": brand.quality_rubric,
            },
        }


def current_render_state(render_id: UUID) -> dict:
    with SessionLocal() as session:
        render = session.get(VideoRender, render_id)
        if render is None:
            raise LookupError("Video render was not found")
        return {"status": render.status, "qc_report": render.qc_report}


def transition_render(render_id: UUID, status: str, *, error_code: str | None = None) -> None:
    with SessionLocal.begin() as session:
        render = session.scalar(select(VideoRender).where(VideoRender.id == render_id).with_for_update())
        if render is None:
            raise LookupError("Video render was not found")
        render.error_code = error_code[:120] if error_code else None
        _change_status(session, render, status, actor="phase3_worker")


def save_plan(render_id: UUID, plan_json: dict) -> UUID:
    with SessionLocal.begin() as session:
        render = session.scalar(select(VideoRender).where(VideoRender.id == render_id).with_for_update())
        if render is None:
            raise LookupError("Video render was not found")
        row = session.scalar(select(ProductionPlan).where(
            ProductionPlan.script_id == render.script_id,
            ProductionPlan.version == render.version,
        ).with_for_update())
        if row is None:
            row = ProductionPlan(
                content_id=render.content_id, script_id=render.script_id,
                script_version=render.script_version, version=render.version,
                plan_json=plan_json, status="CREATED",
            )
            session.add(row)
            session.flush()
        else:
            row.plan_json = plan_json
            row.status = "CREATED"
        render.production_plan_id = row.id
        return row.id


def save_voice_outputs(render_id: UUID, plan_id: UUID, plan_json: dict) -> None:
    with SessionLocal.begin() as session:
        render = session.scalar(select(VideoRender).where(VideoRender.id == render_id).with_for_update())
        plan = session.get(ProductionPlan, plan_id)
        if render is None or plan is None:
            raise LookupError("Render or production plan was not found")
        plan.plan_json = plan_json
        plan.status = "VOICE_READY"
        for scene in plan_json["scenes"]:
            for kind, key, mime in (
                ("SCENE_AUDIO", scene.get("audio_storage_key"), "audio/mpeg"),
                ("SCENE_SUBTITLE", scene.get("subtitle_storage_key"), "application/x-subrip"),
            ):
                if not key:
                    continue
                exists = session.scalar(select(ContentAsset.id).where(
                    ContentAsset.content_id == render.content_id,
                    ContentAsset.asset_type == kind,
                    ContentAsset.storage_key == key,
                ).limit(1))
                if exists is None:
                    session.add(ContentAsset(
                        content_id=render.content_id, asset_type=kind, storage_key=key,
                        mime_type=mime,
                        asset_metadata={"render_id": str(render.id), "scene_index": scene["index"]},
                    ))


def save_render_output(
    render_id: UUID, *, storage_key: str, metadata: dict, qc_report: dict
) -> None:
    with SessionLocal.begin() as session:
        render = session.scalar(select(VideoRender).where(VideoRender.id == render_id).with_for_update())
        if render is None:
            raise LookupError("Video render was not found")
        render.final_storage_key = storage_key
        render.duration_seconds = float(metadata.get("duration_seconds") or 0)
        render.resolution_width = int(metadata.get("width") or 0)
        render.resolution_height = int(metadata.get("height") or 0)
        render.frame_rate = float(metadata.get("fps") or 0)
        render.qc_report = qc_report
        exists = session.scalar(select(ContentAsset.id).where(
            ContentAsset.content_id == render.content_id,
            ContentAsset.asset_type == "FINAL_VIDEO",
            ContentAsset.storage_key == storage_key,
        ).limit(1))
        if exists is None:
            session.add(ContentAsset(
                content_id=render.content_id, asset_type="FINAL_VIDEO",
                storage_key=storage_key, mime_type="video/mp4",
                asset_metadata={"render_id": str(render.id), "render_version": render.version,
                                "duration_seconds": render.duration_seconds},
            ))


def pending_video_reviews(limit: int = 100) -> list[dict]:
    with SessionLocal() as session:
        rows = session.scalars(
            select(VideoRender).where(VideoRender.status == "WAITING_VIDEO_APPROVAL")
            .order_by(VideoRender.created_at).limit(limit)
        ).all()
        storage = ObjectStorage(get_settings())
        results = []
        for row in rows:
            if not row.final_storage_key:
                continue
            results.append({
                "render_id": str(row.id), "render_version": row.version,
                "content_id": str(row.content_id), "script_id": str(row.script_id),
                "script_version": row.script_version,
                "preview_url": storage.signed_url(row.final_storage_key),
                "duration_seconds": row.duration_seconds,
                "resolution": f"{row.resolution_width}x{row.resolution_height}"
                if row.resolution_width and row.resolution_height else None,
                "qc_report": row.qc_report,
            })
        return results


def submit_video_review(render_id: UUID, submission: VideoReviewSubmission) -> dict:
    with SessionLocal.begin() as session:
        existing = session.scalar(select(VideoApproval).where(
            VideoApproval.submission_key == submission.submission_key
        ))
        if existing is not None:
            if (existing.render_id != render_id or existing.render_version != submission.render_version
                    or existing.decision != submission.decision or existing.feedback != submission.feedback
                    or existing.reviewer != submission.reviewer):
                raise ProductionConflict("Submission key was already used with different review data")
            render = session.get(VideoRender, existing.render_id)
            content = session.get(Content, existing.content_id)
            return {
                "status": content.status if content else "RECORDED",
                "content_id": str(existing.content_id),
                "idempotent": True,
            }
        render = session.scalar(select(VideoRender).where(
            VideoRender.id == render_id
        ).with_for_update())
        if render is None:
            raise LookupError("Video render was not found")
        if render.version != submission.render_version or render.status != "WAITING_VIDEO_APPROVAL":
            raise ProductionConflict("This exact video version is no longer awaiting approval")
        if not render.qc_report.get("passed"):
            raise ProductionConflict("A video must pass production QC before human approval")
        session.add(VideoApproval(
            content_id=render.content_id, render_id=render.id,
            render_version=render.version, decision=submission.decision,
            reviewer=submission.reviewer, feedback=submission.feedback,
            submission_key=submission.submission_key,
        ))
        if submission.decision == "APPROVED":
            next_status = "VIDEO_APPROVED"
            _change_status(session, render, next_status, actor="google_sheets_video_reviewer")
        elif submission.decision == "REJECTED":
            render.error_code = "VIDEO_REJECTED_BY_REVIEWER"
            _change_status(session, render, "MANUAL_REVIEW", actor="google_sheets_video_reviewer")
            next_status = "MANUAL_REVIEW"
        else:
            previous_render_status = render.status
            render.status = "VIDEO_REVISION_REQUESTED"
            session.add(StatusHistory(
                entity_type="video_render", entity_id=render.id,
                previous_status=previous_render_status, new_status=render.status,
                actor="google_sheets_video_reviewer",
                details={"feedback": submission.feedback, "render_version": render.version},
            ))
            content = session.get(Content, render.content_id)
            if content is not None:
                previous = content.status
                content.status = "VIDEO_REVISION_REQUESTED"
                session.add(StatusHistory(
                    entity_type="content", entity_id=content.id, previous_status=previous,
                    new_status=content.status, actor="google_sheets_video_reviewer",
                    details={"render_id": str(render.id), "feedback": submission.feedback},
                ))
            if render.version >= 3:
                render.error_code = "MAX_VIDEO_REVISIONS_REACHED"
                _change_status(session, render, "MANUAL_REVIEW", actor="google_sheets_video_reviewer")
                next_status = "MANUAL_REVIEW"
            else:
                version = (session.scalar(select(func.max(VideoRender.version)).where(
                    VideoRender.content_id == render.content_id
                )) or render.version) + 1
                next_render = VideoRender(
                    content_id=render.content_id, script_id=render.script_id,
                    script_version=render.script_version, version=version,
                    status="PRODUCTION_QUEUED", revision_feedback=submission.feedback,
                )
                session.add(next_render)
                session.flush()
                session.add(StatusHistory(
                    entity_type="video_render",
                    entity_id=next_render.id,
                    previous_status=None,
                    new_status=next_render.status,
                    actor="google_sheets_video_reviewer",
                    details={
                        "script_id": str(next_render.script_id),
                        "script_version": next_render.script_version,
                    },
                ))
                content = session.get(Content, render.content_id)
                if content is not None:
                    previous = content.status
                    content.status = "PRODUCTION_QUEUED"
                    session.add(StatusHistory(
                        entity_type="content", entity_id=content.id,
                        previous_status=previous, new_status=content.status,
                        actor="google_sheets_video_reviewer",
                        details={"render_id": str(next_render.id)},
                    ))
                workflow = session.scalar(select(WorkflowRun).where(
                    WorkflowRun.content_id == render.content_id
                ).order_by(WorkflowRun.created_at.desc()).limit(1))
                if workflow is not None:
                    previous = workflow.status
                    workflow.status = "PRODUCTION_QUEUED"
                    workflow.completed_at = None
                    workflow.error_code = None
                    session.add(StatusHistory(
                        entity_type="workflow_run", entity_id=workflow.id,
                        previous_status=previous, new_status=workflow.status,
                        actor="google_sheets_video_reviewer",
                        details={"render_id": str(next_render.id)},
                    ))
                idea = session.get(ContentIdea, workflow.idea_id) if workflow else None
                if idea is not None:
                    previous = idea.status
                    idea.status = "PRODUCTION_QUEUED"
                    session.add(StatusHistory(
                        entity_type="content_idea", entity_id=idea.id,
                        previous_status=previous, new_status=idea.status,
                        actor="google_sheets_video_reviewer",
                        details={"render_id": str(next_render.id)},
                    ))
                session.add(OutboxEvent(
                    topic="content.production.requested", aggregate_id=next_render.id,
                    event_payload={"render_id": str(next_render.id)}, status="PENDING",
                    available_at=datetime.now(timezone.utc),
                ))
                next_status = "PRODUCTION_QUEUED"
        return {
            "status": next_status,
            "content_id": str(render.content_id),
            "idempotent": False,
        }
