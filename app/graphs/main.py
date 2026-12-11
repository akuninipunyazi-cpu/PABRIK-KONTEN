from __future__ import annotations

import logging
import time
from typing import Any, Literal, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command
from sqlalchemy import select

from app.analytics.service import load_job_publication
from app.config.settings import Settings, get_settings
from app.db.models import Content, ContentIdea, Publication, VideoRender, WorkflowRun
from app.db.session import SessionLocal
from app.graphs.analytics import run_analytics_graph
from app.graphs.content_intelligence import (
    build_content_intelligence_graph,
    initial_content_intelligence_state,
)
from app.graphs.distribution import run_distribution_task
from app.graphs.ideation import build_ideation_graph
from app.graphs.learning import run_learning_graph
from app.graphs.production import run_video_production
from app.harness.context import brand_guidelines_ready, resolve_brand_id
from app.intelligence.providers import ProviderNotConfigured, get_content_provider
from app.services.content_intelligence import (
    finish_content_workflow,
    latest_review_for_workflow,
)
from app.services.workflows import finish_workflow, load_workflow_state

logger = logging.getLogger("pabrik_konten.main_graph")
MAIN_STATE_SCHEMA_VERSION = 1
EVENT_SCHEMA_VERSION = 1

WorkflowModule = Literal[
    "ideation",
    "content_intelligence",
    "production",
    "distribution",
    "analytics",
    "learning",
]


class MainWorkflowState(TypedDict, total=False):
    state_schema_version: int
    event_schema_version: int
    module: WorkflowModule
    workflow_id: str
    idea_id: str
    content_id: str
    render_id: str
    publication_id: str
    analytics_job_id: str
    learning_run_id: str
    brand_id: str
    action: str
    status: str
    error_code: str | None
    artifact_refs: dict[str, str]


class UnsupportedWorkflowSchema(ValueError):
    """Raised when an event or checkpoint needs an unsupported schema migration."""


def _get_workflow_refs(session, content_id: UUID) -> dict[str, str]:
    content = session.get(Content, content_id)
    if content is None:
        raise LookupError("Content record not found")
    idea = session.get(ContentIdea, content.idea_id)
    workflow = session.scalar(
        select(WorkflowRun)
        .where(WorkflowRun.content_id == content_id)
        .order_by(WorkflowRun.created_at.desc())
        .limit(1)
    )
    if idea is None or workflow is None:
        raise LookupError("Content workflow references are incomplete")
    return {
        "content_id": str(content.id),
        "idea_id": str(idea.id),
        "workflow_id": str(workflow.id),
    }


def _resolve_references(state: MainWorkflowState) -> MainWorkflowState:
    module = state["module"]
    resolved = dict(state)
    if module in {"ideation", "content_intelligence"}:
        refs = load_workflow_state(UUID(state["workflow_id"]))
        resolved.update({key: refs[key] for key in ("workflow_id", "idea_id", "content_id")})
    elif module == "production":
        with SessionLocal() as session:
            render = session.get(VideoRender, UUID(state["render_id"]))
            if render is None:
                raise LookupError("Video render not found")
            resolved.update(_get_workflow_refs(session, render.content_id))
    elif module == "distribution":
        with SessionLocal() as session:
            publication = session.get(Publication, UUID(state["publication_id"]))
            if publication is None:
                raise LookupError("Publication not found")
            resolved.update(_get_workflow_refs(session, publication.content_id))
    elif module == "analytics":
        _job, publication = load_job_publication(UUID(state["analytics_job_id"]))
        with SessionLocal() as session:
            resolved.update(_get_workflow_refs(session, publication.content_id))
    return resolved


def _run_ideation(
    workflow_id: UUID, checkpointer: BaseCheckpointSaver
) -> dict[str, str]:
    state = load_workflow_state(workflow_id)
    if state["status"] != "IDEA_RECEIVED":
        return {"status": state["status"]}
    graph = build_ideation_graph(checkpointer)
    result = graph.invoke(
        state,
        config={"configurable": {"thread_id": state["workflow_id"]}},
    )
    finish_workflow(workflow_id, result)
    return {"status": result.get("status", "UNKNOWN")}


def _run_content_intelligence(
    workflow_id: UUID, settings: Settings, checkpointer: BaseCheckpointSaver
) -> dict[str, str]:
    state = load_workflow_state(workflow_id)
    if state["status"] == "IDEA_VALIDATED":
        finish_content_workflow(workflow_id, "IDEA_VALIDATED")
        return {"status": "IDEA_VALIDATED", "handoff": "awaiting_explicit_start"}

    resumable_statuses = {
        "QUEUED_FOR_PHASE2",
        "SCRIPT_REVISION_REQUESTED",
        "SCRIPT_APPROVED",
        "RESEARCHING",
        "FACT_CHECKING",
        "STRATEGIZING",
        "SCRIPT_GENERATING",
        "SCRIPT_QC",
        "WAITING_SCRIPT_APPROVAL",
    }
    if state["status"] not in resumable_statuses:
        return {"status": state["status"]}

    if settings.content_intelligence_mode == "disabled":
        finish_content_workflow(
            workflow_id,
            "MANUAL_REVIEW",
            error_code="CONTENT_INTELLIGENCE_DISABLED_DURING_WORKFLOW",
        )
        return {
            "status": "MANUAL_REVIEW",
            "error_code": "CONTENT_INTELLIGENCE_DISABLED_DURING_WORKFLOW",
        }

    if settings.content_intelligence_mode == "live":
        if not brand_guidelines_ready():
            finish_content_workflow(
                workflow_id, "MANUAL_REVIEW", error_code="BRAND_GUIDELINES_NOT_READY"
            )
            return {"status": "MANUAL_REVIEW", "error_code": "BRAND_GUIDELINES_NOT_READY"}
        try:
            get_content_provider("live", settings)
        except ProviderNotConfigured:
            finish_content_workflow(
                workflow_id, "MANUAL_REVIEW", error_code="LIVE_PROVIDER_NOT_CONFIGURED"
            )
            return {"status": "MANUAL_REVIEW", "error_code": "LIVE_PROVIDER_NOT_CONFIGURED"}

    content_graph = build_content_intelligence_graph(checkpointer)
    config = {
        "configurable": {
            "thread_id": state["workflow_id"],
            "checkpoint_ns": "content_intelligence",
        }
    }
    snapshot = content_graph.get_state(config)
    if snapshot and snapshot.values:
        has_pending_interrupt = any(
            getattr(task, "interrupts", ()) for task in snapshot.tasks
        )
        decision = (
            latest_review_for_workflow(
                workflow_id,
                UUID(snapshot.values["script_id"]),
                snapshot.values["script_version"],
            )
            if has_pending_interrupt
            else None
        )
        if has_pending_interrupt and decision is None:
            raise RuntimeError("No review decision matches the pending script version")
        result = (
            content_graph.invoke(Command(resume=decision), config=config)
            if decision is not None
            else content_graph.invoke(None, config=config)
        )
    else:
        result = content_graph.invoke(
            initial_content_intelligence_state(workflow_id), config=config
        )
    if result.get("__interrupt__"):
        return {"status": "WAITING_SCRIPT_APPROVAL"}
    return {"status": result.get("status", "UNKNOWN")}


def build_main_graph(checkpointer: BaseCheckpointSaver):
    settings = get_settings()

    def ideation_node(state: MainWorkflowState) -> dict[str, Any]:
        result = _run_ideation(UUID(state["workflow_id"]), checkpointer)
        return {"status": result["status"], "error_code": result.get("error_code")}

    def content_intelligence_node(state: MainWorkflowState) -> dict[str, Any]:
        result = _run_content_intelligence(
            UUID(state["workflow_id"]), settings, checkpointer
        )
        return {"status": result["status"], "error_code": result.get("error_code")}

    def production_node(state: MainWorkflowState) -> dict[str, Any]:
        result = run_video_production(UUID(state["render_id"]), checkpointer)
        return {"status": result.get("status", "UNKNOWN")}

    def distribution_node(state: MainWorkflowState) -> dict[str, Any]:
        result = run_distribution_task(UUID(state["publication_id"]), state["action"])
        return {"status": result.get("status", "COMPLETED")}

    def analytics_node(state: MainWorkflowState) -> dict[str, Any]:
        result = run_analytics_graph(UUID(state["analytics_job_id"]), settings)
        return {"status": result.get("result_status", "COMPLETED")}

    def learning_node(state: MainWorkflowState) -> dict[str, Any]:
        result = run_learning_graph(UUID(state["learning_run_id"]), settings)
        summary = result.get("result", {})
        return {"status": summary.get("status", "COMPLETED")}

    graph = StateGraph(MainWorkflowState)
    graph.add_node("ideation", ideation_node)
    graph.add_node("content_intelligence", content_intelligence_node)
    graph.add_node("production", production_node)
    graph.add_node("distribution", distribution_node)
    graph.add_node("analytics", analytics_node)
    graph.add_node("learning", learning_node)
    graph.add_conditional_edges(
        START,
        lambda state: state["module"],
        {
            "ideation": "ideation",
            "content_intelligence": "content_intelligence",
            "production": "production",
            "distribution": "distribution",
            "analytics": "analytics",
            "learning": "learning",
        },
    )
    for module in (
        "ideation",
        "content_intelligence",
        "production",
        "distribution",
        "analytics",
        "learning",
    ):
        graph.add_edge(module, END)
    return graph.compile(checkpointer=checkpointer)


def _correlation_id(state: MainWorkflowState) -> str:
    for key in (
        "workflow_id", "render_id", "publication_id", "analytics_job_id", "learning_run_id"
    ):
        value = state.get(key)
        if value:
            return value
    raise ValueError("A stable workflow or job identifier is required")


def _validate_state(state: MainWorkflowState) -> None:
    if state.get("state_schema_version") != MAIN_STATE_SCHEMA_VERSION:
        raise UnsupportedWorkflowSchema("Unsupported Main Graph state schema version")
    if state.get("event_schema_version") != EVENT_SCHEMA_VERSION:
        raise UnsupportedWorkflowSchema("Unsupported outbox event schema version")
    resolve_brand_id(state.get("brand_id"))
    module = state.get("module")
    required_ids = {
        "ideation": "workflow_id",
        "content_intelligence": "workflow_id",
        "production": "render_id",
        "distribution": "publication_id",
        "analytics": "analytics_job_id",
        "learning": "learning_run_id",
    }
    if module not in required_ids:
        raise ValueError("Unsupported Main Graph module")
    identifier = state.get(required_ids[module])
    if not identifier:
        raise ValueError("The requested Main Graph module is missing its stable identifier")
    UUID(identifier)
    if module == "distribution" and state.get("action") not in {
        "prepare_variant", "publish", "check_status"
    }:
        raise ValueError("Unsupported distribution action")


def run_main_graph(
    module: WorkflowModule,
    *,
    workflow_id: str | None = None,
    render_id: str | None = None,
    publication_id: str | None = None,
    analytics_job_id: str | None = None,
    learning_run_id: str | None = None,
    action: str | None = None,
    event_schema_version: int = EVENT_SCHEMA_VERSION,
) -> dict[str, Any]:
    from langgraph.checkpoint.postgres import PostgresSaver

    settings = get_settings()
    initial_state: MainWorkflowState = {
        "state_schema_version": MAIN_STATE_SCHEMA_VERSION,
        "event_schema_version": event_schema_version,
        "module": module,
        "brand_id": settings.default_brand_id,
        "status": "QUEUED",
        "error_code": None,
        "artifact_refs": {},
    }
    for name, value in (
        ("workflow_id", workflow_id),
        ("render_id", render_id),
        ("publication_id", publication_id),
        ("analytics_job_id", analytics_job_id),
        ("learning_run_id", learning_run_id),
        ("action", action),
    ):
        if value is not None:
            initial_state[name] = value
    _validate_state(initial_state)
    initial_state = _resolve_references(initial_state)
    correlation_id = _correlation_id(initial_state)
    started = time.perf_counter()
    logger.info(
        "main_graph_started",
        extra={"event_data": {
            "correlation_id": correlation_id,
            "workflow_id": initial_state.get("workflow_id"),
            "content_id": initial_state.get("content_id"),
            "module": module,
            "state_schema_version": MAIN_STATE_SCHEMA_VERSION,
            "event_schema_version": event_schema_version,
        }},
    )
    try:
        with PostgresSaver.from_conn_string(settings.checkpoint_database_url) as checkpointer:
            graph = build_main_graph(checkpointer)
            result = graph.invoke(
                initial_state,
                config={
                    "configurable": {
                        "thread_id": correlation_id,
                        "checkpoint_ns": "main_workflow",
                    }
                },
            )
    except Exception as exc:
        logger.error(
            "main_graph_failed",
            extra={"event_data": {
                "correlation_id": correlation_id,
                "workflow_id": initial_state.get("workflow_id"),
                "content_id": initial_state.get("content_id"),
                "module": module,
                "error_code": type(exc).__name__,
                "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            }},
        )
        raise
    logger.info(
        "main_graph_completed",
        extra={"event_data": {
            "correlation_id": correlation_id,
            "workflow_id": result.get("workflow_id"),
            "content_id": result.get("content_id"),
            "module": module,
            "status": result.get("status"),
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
        }},
    )
    return result
