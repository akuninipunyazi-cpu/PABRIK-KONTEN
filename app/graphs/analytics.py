from __future__ import annotations

from typing import Any, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.analytics.providers import AnalyticsProviderError, MetricsResult, fetch_metrics
from app.analytics.service import load_job_publication, persist_snapshot
from app.config.settings import Settings
from app.db.models import Publication
from app.db.session import SessionLocal
from app.harness.permissions import Permission
from app.harness.tool_registry import ToolRegistry


class AnalyticsState(TypedDict, total=False):
    job_id: str
    publication_id: str
    publication: dict[str, Any]
    metrics: dict[str, Any]
    provider_metadata: dict[str, Any]
    result_status: str


def build_analytics_tool_registry(settings: Settings) -> ToolRegistry:
    registry = ToolRegistry()

    def load_publication(job_id: str) -> dict[str, Any]:
        job, publication = load_job_publication(UUID(job_id))
        return {
            "job_id": str(job.id), "publication_id": str(publication.id),
            "platform": publication.platform,
            "platform_post_id": publication.platform_post_id,
            "published_at": publication.published_at.isoformat() if publication.published_at else None,
            "snapshot_stage": job.snapshot_stage,
        }

    def collect(publication_id: str) -> dict[str, Any]:
        with SessionLocal() as session:
            publication = session.get(Publication, UUID(publication_id))
            if publication is None:
                raise AnalyticsProviderError("ANALYTICS_PUBLICATION_NOT_FOUND")
            session.expunge(publication)
        result = fetch_metrics(publication, settings)
        return {"metrics": result.metrics, "provider_metadata": result.metadata}

    def save(job_id: str, metrics: dict[str, Any], provider_metadata: dict[str, Any]) -> str:
        return persist_snapshot(
            UUID(job_id), MetricsResult(metrics=metrics, metadata=provider_metadata)
        )

    registry.register("analytics.load_publication", Permission.ANALYTICS_READ, load_publication)
    registry.register("analytics.get_analytics", Permission.ANALYTICS_FETCH, collect)
    registry.register("analytics.save_snapshot", Permission.ANALYTICS_WRITE, save)
    return registry


def run_analytics_graph(job_id: UUID, settings: Settings) -> dict[str, Any]:
    registry = build_analytics_tool_registry(settings)

    def load_node(state: AnalyticsState) -> dict[str, Any]:
        return {
            "publication": registry.execute(
                "analytics.load_publication", "analytics_agent", job_id=state["job_id"]
            )
        }

    def fetch_node(state: AnalyticsState) -> dict[str, Any]:
        return registry.execute(
            "analytics.get_analytics", "analytics_agent",
            publication_id=state["publication"]["publication_id"],
        )

    def save_node(state: AnalyticsState) -> dict[str, Any]:
        result_status = registry.execute(
            "analytics.save_snapshot", "analytics_agent",
            job_id=state["job_id"], metrics=state["metrics"],
            provider_metadata=state["provider_metadata"],
        )
        return {"result_status": result_status}

    graph = StateGraph(AnalyticsState)
    graph.add_node("load_publication", load_node)
    graph.add_node("fetch_metrics", fetch_node)
    graph.add_node("save_snapshot", save_node)
    graph.add_edge(START, "load_publication")
    graph.add_edge("load_publication", "fetch_metrics")
    graph.add_edge("fetch_metrics", "save_snapshot")
    graph.add_edge("save_snapshot", END)
    return graph.compile().invoke({"job_id": str(job_id)})
