from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.harness.default_tools import build_default_tool_registry


class IdeaState(TypedDict):
    idea_id: str
    content_id: str
    workflow_id: str
    source_row_key: str
    raw_idea: str
    category: str
    target_audience: str
    domain_knowledge: str | None
    status: str
    error_code: str | None


def validate_idea(state: IdeaState) -> dict[str, str | None]:
    result = build_default_tool_registry().execute(
        "ideas.validate",
        role="ideation",
        raw_idea=state.get("raw_idea", ""),
        category=state.get("category", ""),
        target_audience=state.get("target_audience", ""),
    )
    if not result["valid"]:
        return {
            "status": "NEEDS_REVISION",
            "error_code": result["error_code"],
        }
    return {"status": "IDEA_VALIDATED", "error_code": None}


def build_ideation_graph(checkpointer):
    graph = StateGraph(IdeaState)
    graph.add_node("validate_idea", validate_idea)
    graph.add_edge(START, "validate_idea")
    graph.add_edge("validate_idea", END)
    return graph.compile(checkpointer=checkpointer)
