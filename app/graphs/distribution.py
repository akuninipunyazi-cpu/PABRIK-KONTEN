from typing import Literal, TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph

from app.config.settings import get_settings
from app.distribution.tools import build_distribution_tool_registry


class DistributionState(TypedDict):
    publication_id: str
    action: Literal["prepare_variant", "publish", "check_status"]


def run_distribution_task(publication_id: UUID, action: str) -> dict:
    if action not in {"prepare_variant", "publish", "check_status"}:
        raise ValueError("Unsupported distribution action")

    def execute(state: DistributionState) -> dict:
        tool_name = {
            "prepare_variant": "tiktok.prepare_variant",
            "publish": "tiktok.direct_post",
            "check_status": "tiktok.fetch_status",
        }[state["action"]]
        build_distribution_tool_registry(get_settings()).execute(
            tool_name,
            role="distribution",
            publication_id=UUID(state["publication_id"]),
        )
        return {"publication_id": state["publication_id"], "action": state["action"]}

    graph = StateGraph(DistributionState)
    graph.add_node("execute", execute)
    graph.add_edge(START, "execute")
    graph.add_edge("execute", END)
    return graph.compile().invoke({"publication_id": str(publication_id), "action": action})
