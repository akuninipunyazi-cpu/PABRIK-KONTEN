from langgraph.checkpoint.memory import InMemorySaver

from app.graphs.ideation import build_ideation_graph


def state():
    return {
        "idea_id": "idea-uuid",
        "content_id": "content-uuid",
        "workflow_id": "workflow-uuid",
        "source_row_key": "sheet:tab:row",
        "raw_idea": "A concrete idea",
        "category": "Education",
        "target_audience": "Learners",
        "domain_knowledge": None,
        "status": "IDEA_RECEIVED",
        "error_code": None,
    }


def test_graph_validates_idea_and_checkpoints_state():
    graph = build_ideation_graph(InMemorySaver())
    result = graph.invoke(
        state(),
        config={"configurable": {"thread_id": "workflow-uuid"}},
    )
    assert result["status"] == "IDEA_VALIDATED"
    assert result["error_code"] is None


def test_graph_routes_missing_business_fields_to_revision():
    graph = build_ideation_graph(InMemorySaver())
    invalid = state()
    invalid["raw_idea"] = "  "
    result = graph.invoke(
        invalid,
        config={"configurable": {"thread_id": "workflow-invalid"}},
    )
    assert result["status"] == "NEEDS_REVISION"
    assert result["error_code"] == "MISSING_RAW_IDEA"
