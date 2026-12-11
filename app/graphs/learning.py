from __future__ import annotations

from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.config.settings import Settings
from app.harness.permissions import Permission
from app.harness.tool_registry import ToolRegistry
from app.learning.engine import analyze_learning_dataset
from app.learning.service import load_learning_inputs, persist_learning_results


class LearningState(TypedDict, total=False):
    run_id: str
    inputs: dict
    analysis: dict
    result: dict


def build_learning_tool_registry(settings: Settings) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        "learning.load_7d_dataset",
        Permission.ANALYTICS_READ,
        lambda run_id: load_learning_inputs(UUID(run_id)),
    )
    registry.register(
        "learning.analyze_dataset",
        Permission.LEARNING_ANALYZE,
        lambda datasets, analysis_period: analyze_learning_dataset(
            datasets, analysis_period=analysis_period, settings=settings
        ),
    )
    registry.register(
        "learning.persist_insights",
        Permission.LEARNING_WRITE,
        lambda run_id, inputs, analysis: persist_learning_results(
            UUID(run_id), inputs, analysis
        ),
    )
    return registry


def run_learning_graph(run_id: UUID, settings: Settings) -> dict:
    registry = build_learning_tool_registry(settings)

    def load_node(state: LearningState) -> dict:
        inputs = registry.execute(
            "learning.load_7d_dataset",
            "learning_agent",
            run_id=state["run_id"],
        )
        return {"inputs": inputs}

    def analyze_node(state: LearningState) -> dict:
        inputs = state["inputs"]
        analysis = registry.execute(
            "learning.analyze_dataset",
            "learning_agent",
            datasets=inputs["datasets"],
            analysis_period=inputs["analysis_period"],
        )
        return {"analysis": analysis}

    def persist_node(state: LearningState) -> dict:
        result = registry.execute(
            "learning.persist_insights",
            "learning_agent",
            run_id=state["run_id"],
            inputs=state["inputs"],
            analysis=state["analysis"],
        )
        return {"result": result}

    graph = StateGraph(LearningState)
    graph.add_node("load_7d_dataset", load_node)
    graph.add_node("analyze_historical_performance", analyze_node)
    graph.add_node("persist_insights_and_recommendations", persist_node)
    graph.add_edge(START, "load_7d_dataset")
    graph.add_edge("load_7d_dataset", "analyze_historical_performance")
    graph.add_edge("analyze_historical_performance", "persist_insights_and_recommendations")
    graph.add_edge("persist_insights_and_recommendations", END)
    return graph.compile().invoke({"run_id": str(run_id)})
