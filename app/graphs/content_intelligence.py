from __future__ import annotations

from dataclasses import asdict
from functools import wraps
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.config.settings import get_settings
from app.harness.context import load_brand_context
from app.intelligence.providers import get_content_provider
from app.intelligence.qc import evaluate_qc
from app.intelligence.tools import build_intelligence_tool_registry
from app.intelligence.schemas import (
    FactCheckOutput,
    QCOutput,
    ResearchBriefOutput,
    ScriptOutput,
    SourceCandidate,
    StrategyOutput,
)
from app.services.content_intelligence import (
    finish_content_workflow,
    load_content_context,
    record_agent_run,
    save_qc,
    save_fact_check,
    save_research,
    save_script,
    save_strategy,
    update_stage,
)

MAX_REVISIONS = 3


class IntelligenceState(TypedDict, total=False):
    workflow_id: str
    content_id: str
    idea_id: str
    raw_idea: str
    category: str
    target_audience: str
    domain_knowledge: str | None
    brand_id: str
    brand_context: dict[str, Any]
    provider_mode: str
    sources: list[dict]
    research_brief: dict
    research_brief_id: str
    fact_check: dict
    strategy: dict
    strategy_id: str
    script: dict
    script_id: str
    script_version: int
    qc_report: dict
    revision_count: int
    revision_feedback: str | None
    review_decision: dict | None
    status: str
    error_code: str | None


def _ids(state: IntelligenceState) -> tuple[UUID, UUID]:
    return UUID(state["workflow_id"]), UUID(state["content_id"])


def _provider(mode: str | None = None):
    return get_content_provider(mode or get_settings().content_intelligence_mode)


def _context(state: IntelligenceState) -> dict:
    context = state.get("brand_context", {})
    brand_id = state.get("brand_id", get_settings().default_brand_id)
    if context.get("brand_id", brand_id) != brand_id:
        raise PermissionError("Content context does not match the authorized brand")
    return context


def _record(state: IntelligenceState, agent: str, output: dict, provider) -> None:
    workflow_id, content_id = _ids(state)
    settings = get_settings()
    usage = getattr(provider, "usage", {})
    input_tokens = usage.get("input_tokens")
    output_tokens = usage.get("output_tokens")
    input_rate = settings.openai_input_cost_per_million_usd
    output_rate = settings.openai_output_cost_per_million_usd
    estimated_cost = None
    if input_tokens is not None and output_tokens is not None and input_rate is not None and output_rate is not None:
        estimated_cost = (input_tokens * input_rate + output_tokens * output_rate) / 1_000_000
    record_agent_run(
        workflow_id,
        content_id,
        agent_name=agent,
        provider=provider.name,
        model=provider.model,
        input_data={"content_id": str(content_id), "agent": agent, "state": state},
        output_metadata={"mode": provider.mode, **output},
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_cost_usd=estimated_cost,
        duration_ms=getattr(provider, "duration_ms", None),
    )


def _track_failures(agent_name: str, node):
    @wraps(node)
    def tracked(state: IntelligenceState):
        try:
            return node(state)
        except Exception as exc:
            try:
                workflow_id, content_id = _ids(state)
                record_agent_run(
                    workflow_id,
                    content_id,
                    agent_name=agent_name,
                    provider=state.get("provider_mode", get_settings().content_intelligence_mode),
                    model=get_settings().openai_model if state.get("provider_mode") == "live" else None,
                    input_data={"content_id": str(content_id), "agent": agent_name, "state": state},
                    output_metadata={},
                    status="FAILED",
                    error_code=type(exc).__name__[:120],
                )
            except Exception:
                pass
            raise

    return tracked


def research_node(state: IntelligenceState) -> dict:
    update_stage(UUID(state["workflow_id"]), "RESEARCHING")
    provider = _provider(state.get("provider_mode"))
    tools = build_intelligence_tool_registry(provider)
    idea = {key: state[key] for key in ("raw_idea", "category", "target_audience", "domain_knowledge")}
    sources = tools.execute(
        "research.search", role="research", query=f"{idea['raw_idea']} {idea['category']}"
    )[:10]
    unique_sources: dict[str, SourceCandidate] = {}
    for source in sources:
        unique_sources.setdefault(str(source.url), source)
    sources = list(unique_sources.values())
    brief = tools.execute(
        "research.synthesize", role="research", idea=idea, sources=sources, context=_context(state)
    )
    content_id = UUID(state["content_id"])
    brief_id = save_research(content_id, brief, sources)
    source_data = [source.model_dump(mode="json") for source in sources]
    payload = brief.model_dump(mode="json")
    _record(state, "research", {"source_count": len(source_data), "brief_version": 1}, provider)
    return {
        "sources": source_data,
        "research_brief": payload,
        "research_brief_id": str(brief_id),
        "provider_mode": provider.mode,
        "revision_count": 0,
        "status": "RESEARCHING",
    }


def fact_check_node(state: IntelligenceState) -> dict:
    update_stage(UUID(state["workflow_id"]), "FACT_CHECKING")
    provider = _provider(state.get("provider_mode"))
    tools = build_intelligence_tool_registry(provider)
    brief = ResearchBriefOutput.model_validate(state["research_brief"])
    sources = [SourceCandidate.model_validate(item) for item in state.get("sources", [])]
    result = tools.execute("research.fact_check", role="fact_checker", brief=brief, sources=sources)
    known_urls = {str(source.url) for source in sources}
    unsupported = list(result.unsupported_claims)
    valid_supported = []
    claims_by_text = {claim.claim: claim for claim in brief.claims}
    for claim_text in result.supported_claims:
        claim = claims_by_text.get(claim_text)
        if claim and claim.source_urls and all(str(url) in known_urls for url in claim.source_urls):
            valid_supported.append(claim_text)
        else:
            unsupported.append(claim_text)
    for claim in brief.claims:
        if (
            claim.claim not in valid_supported
            or not claim.source_urls
            or any(str(url) not in known_urls for url in claim.source_urls)
        ):
            unsupported.append(claim.claim)
    result = FactCheckOutput(
        supported_claims=valid_supported,
        unsupported_claims=list(dict.fromkeys(unsupported)),
        warnings=result.warnings,
    )
    save_fact_check(UUID(state["research_brief_id"]), result)
    _record(state, "fact_checker", {"supported_count": len(result.supported_claims), "unsupported_count": len(result.unsupported_claims)}, provider)
    return {"fact_check": result.model_dump(mode="json"), "status": "FACT_CHECKING"}


def strategy_node(state: IntelligenceState) -> dict:
    update_stage(UUID(state["workflow_id"]), "STRATEGIZING")
    provider = _provider(state.get("provider_mode"))
    tools = build_intelligence_tool_registry(provider)
    idea = {key: state[key] for key in ("raw_idea", "category", "target_audience", "domain_knowledge")}
    brief = ResearchBriefOutput.model_validate(state["research_brief"])
    fact_check = FactCheckOutput.model_validate(state["fact_check"])
    strategy = tools.execute(
        "strategy.create",
        role="strategist",
        idea=idea,
        brief=brief,
        fact_check=fact_check,
        context=_context(state),
    )
    strategy_id = save_strategy(UUID(state["content_id"]), UUID(state["research_brief_id"]), strategy)
    _record(state, "strategist", {"strategy_version": 1}, provider)
    return {"strategy": strategy.model_dump(mode="json"), "strategy_id": str(strategy_id), "status": "STRATEGIZING"}


def script_node(state: IntelligenceState) -> dict:
    update_stage(UUID(state["workflow_id"]), "SCRIPT_GENERATING")
    provider = _provider(state.get("provider_mode"))
    tools = build_intelligence_tool_registry(provider)
    idea = {key: state[key] for key in ("raw_idea", "category", "target_audience", "domain_knowledge")}
    script = tools.execute(
        "script.generate",
        role="script",
        idea=idea,
        strategy=StrategyOutput.model_validate(state["strategy"]),
        brief=ResearchBriefOutput.model_validate(state["research_brief"]),
        feedback=state.get("revision_feedback"),
        context=_context(state),
    )
    script_id, version = save_script(
        UUID(state["content_id"]),
        UUID(state["research_brief_id"]),
        UUID(state["strategy_id"]),
        script,
    )
    _record(state, "scriptwriter", {"script_version": version, "mock": provider.mode == "mock"}, provider)
    return {
        "script": script.model_dump(mode="json"),
        "script_id": str(script_id),
        "script_version": version,
        "provider_mode": provider.mode,
        "status": "SCRIPT_GENERATING",
    }


def qc_node(state: IntelligenceState) -> dict:
    update_stage(UUID(state["workflow_id"]), "SCRIPT_QC")
    provider = _provider(state.get("provider_mode"))
    tools = build_intelligence_tool_registry(provider)
    script = ScriptOutput.model_validate(state["script"])
    brief = ResearchBriefOutput.model_validate(state["research_brief"])
    report = tools.execute(
        "script.quality_check",
        role="quality_control",
        script=script,
        brief=brief,
        context=_context(state),
    )
    fact_check = FactCheckOutput.model_validate(state["fact_check"])
    report = evaluate_qc(
        report,
        script,
        fact_check,
        {item["url"] for item in state.get("sources", [])},
        _context(state),
    )
    save_qc(UUID(state["script_id"]), report)
    _record(state, "script_qc", {"passed": report.passed, "finding_count": len(report.findings)}, provider)
    return {"qc_report": report.model_dump(mode="json"), "status": "SCRIPT_QC"}


def qc_route(state: IntelligenceState) -> str:
    if state["qc_report"]["passed"]:
        return "review"
    if state.get("revision_count", 0) < MAX_REVISIONS:
        return "revise"
    return "manual_review"


def revise_node(state: IntelligenceState) -> dict:
    count = state.get("revision_count", 0) + 1
    update_stage(UUID(state["workflow_id"]), "SCRIPT_REVISION_REQUESTED")
    return {
        "revision_count": count,
        "revision_feedback": "; ".join(state["qc_report"].get("findings", []))[:4000],
    }


def review_node(state: IntelligenceState) -> dict:
    update_stage(UUID(state["workflow_id"]), "WAITING_SCRIPT_APPROVAL")
    _record(state, "human_approval_gate", {"script_version": state["script_version"]})
    decision = interrupt(
        {
            "type": "script_review",
            "content_id": state["content_id"],
            "script_id": state["script_id"],
            "script_version": state["script_version"],
            "script": state["script"],
            "qc_report": state["qc_report"],
            "provider_mode": state.get("provider_mode", "live"),
        }
    )
    return {"review_decision": decision}


def review_route(state: IntelligenceState) -> str:
    decision = state.get("review_decision") or {}
    choice = decision.get("decision")
    if choice == "APPROVED":
        return "approved"
    if choice == "REJECTED":
        return "rejected"
    if choice == "REVISION_REQUESTED" and state.get("revision_count", 0) < MAX_REVISIONS:
        return "review_revision"
    return "manual_review"


def review_revision_node(state: IntelligenceState) -> dict:
    decision = state.get("review_decision") or {}
    count = state.get("revision_count", 0) + 1
    update_stage(UUID(state["workflow_id"]), "SCRIPT_REVISION_REQUESTED")
    return {"revision_count": count, "revision_feedback": decision.get("feedback", "")}


def approved_node(state: IntelligenceState) -> dict:
    mock = state.get("provider_mode") == "mock"
    status = "MOCK_SCRIPT_APPROVED" if mock else "SCRIPT_APPROVED"
    finish_content_workflow(UUID(state["workflow_id"]), status)
    return {"status": status}


def rejected_node(state: IntelligenceState) -> dict:
    finish_content_workflow(UUID(state["workflow_id"]), "NEEDS_REVISION")
    return {"status": "NEEDS_REVISION"}


def manual_review_node(state: IntelligenceState) -> dict:
    finish_content_workflow(UUID(state["workflow_id"]), "MANUAL_REVIEW", error_code="QC_OR_REVISION_LIMIT")
    return {"status": "MANUAL_REVIEW", "error_code": "QC_OR_REVISION_LIMIT"}


def build_content_intelligence_graph(checkpointer: BaseCheckpointSaver):
    graph = StateGraph(IntelligenceState)
    graph.add_node("research", _track_failures("research", research_node))
    graph.add_node("fact_check", _track_failures("fact_checker", fact_check_node))
    graph.add_node("strategy", _track_failures("strategist", strategy_node))
    graph.add_node("script", _track_failures("scriptwriter", script_node))
    graph.add_node("qc", _track_failures("script_qc", qc_node))
    graph.add_node("revise", revise_node)
    graph.add_node("review", review_node)
    graph.add_node("review_revision", review_revision_node)
    graph.add_node("approved", approved_node)
    graph.add_node("rejected", rejected_node)
    graph.add_node("manual_review", manual_review_node)
    graph.add_edge(START, "research")
    graph.add_edge("research", "fact_check")
    graph.add_edge("fact_check", "strategy")
    graph.add_edge("strategy", "script")
    graph.add_edge("script", "qc")
    graph.add_conditional_edges("qc", qc_route, {"review": "review", "revise": "revise", "manual_review": "manual_review"})
    graph.add_edge("revise", "script")
    graph.add_conditional_edges("review", review_route, {"approved": "approved", "rejected": "rejected", "review_revision": "review_revision", "manual_review": "manual_review"})
    graph.add_edge("review_revision", "script")
    graph.add_edge("approved", END)
    graph.add_edge("rejected", END)
    graph.add_edge("manual_review", END)
    return graph.compile(checkpointer=checkpointer)


def initial_content_intelligence_state(workflow_id: UUID) -> IntelligenceState:
    source = load_content_context(workflow_id)
    settings = get_settings()
    return {
        **source,
        "brand_id": settings.default_brand_id,
        "brand_context": asdict(load_brand_context(settings.default_brand_id)),
        "provider_mode": settings.content_intelligence_mode,
        "revision_count": 0,
        "revision_feedback": None,
        "review_decision": None,
        "error_code": None,
    }


def resume_content_intelligence(graph, workflow_id: UUID, decision: dict) -> dict:
    config = {"configurable": {"thread_id": str(workflow_id), "checkpoint_ns": "content_intelligence"}}
    return graph.invoke(Command(resume=decision), config=config)
