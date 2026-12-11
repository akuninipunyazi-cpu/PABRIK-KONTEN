from __future__ import annotations

import math
from typing import TypedDict
from uuid import UUID

from langgraph.graph import END, START, StateGraph
from langgraph.checkpoint.base import BaseCheckpointSaver

from app.config.settings import get_settings
from app.production.planner import ProductionPlanner
from app.production.qc import quality_check
from app.production.schemas import ProductionPlan
from app.production.tools import build_production_tool_registry
from app.production.voice import ElevenLabsVoice, aligned_subtitles, to_srt
from app.services.production import (
    current_render_state,
    load_production_input,
    save_plan,
    save_render_output,
    save_voice_outputs,
    transition_render,
)


class ProductionState(TypedDict, total=False):
    render_id: str
    context: dict
    plan_id: str
    plan: dict
    metadata: dict
    qc_report: dict
    status: str


def build_production_graph(checkpointer: BaseCheckpointSaver | None = None):
    def plan_scene(state: ProductionState) -> dict:
        render_id = UUID(state["render_id"])
        settings = get_settings()
        transition_render(render_id, "PRODUCTION_PLANNING")
        context = load_production_input(render_id)
        planner = ProductionPlanner(settings)
        plan = planner.create_plan(
            content_id=context["content_id"],
            workflow_id=context["workflow_id"],
            brand_id=context["brand_id"],
            script_id=context["script_id"],
            script_version=context["script_version"],
            render_version=context["render_version"],
            script=context["script"],
            brand=context["brand"],
            reviewer_feedback=context["reviewer_feedback"],
        )
        tools = build_production_tool_registry(settings)
        plan_json = tools.execute(
            "remotion.validate_composition",
            role="production",
            plan=plan.model_dump(mode="json"),
        )
        plan_id = save_plan(render_id, plan_json)
        return {"context": context, "plan_id": str(plan_id), "plan": plan_json}

    def generate_voice_and_captions(state: ProductionState) -> dict:
        render_id = UUID(state["render_id"])
        settings = get_settings()
        transition_render(render_id, "VOICE_GENERATING")
        plan = ProductionPlan.model_validate(state["plan"])
        voice = ElevenLabsVoice(settings)
        storage = ObjectStorage(settings)
        cursor = 0
        for scene in plan.scenes:
            if not scene.audio_storage_key or not scene.subtitle_storage_key or not scene.subtitles:
                audio, alignment, duration = voice.synthesize(scene.narration)
                base = f"content/{plan.content_id}/renders/{render_id}/scene-{scene.index:02d}"
                scene.audio_storage_key = f"{base}.mp3"
                scene.subtitle_storage_key = f"{base}.srt"
                scene.subtitles = aligned_subtitles(alignment, plan.fps)
                scene.duration_seconds = duration
                storage.put_bytes(scene.audio_storage_key, audio, "audio/mpeg")
                storage.put_bytes(
                    scene.subtitle_storage_key,
                    to_srt(alignment).encode("utf-8"),
                    "application/x-subrip",
                )
            scene.duration_frames = max(1, math.ceil(float(scene.duration_seconds or 0) * plan.fps))
            scene.start_frame = cursor
            cursor += scene.duration_frames
        plan.total_frames = cursor
        plan_json = plan.model_dump(mode="json")
        save_voice_outputs(render_id, UUID(state["plan_id"]), plan_json)
        return {"plan": plan_json}

    def render_video(state: ProductionState) -> dict:
        render_id = UUID(state["render_id"])
        settings = get_settings()
        transition_render(render_id, "RENDERING")
        result = build_production_tool_registry(settings).execute(
            "remotion.render_video",
            role="production",
            plan=state["plan"],
            render_id=str(render_id),
        )
        return result

    def video_qc(state: ProductionState) -> dict:
        render_id = UUID(state["render_id"])
        transition_render(render_id, "VIDEO_QC")
        metadata = state["metadata"]
        report = quality_check(state["plan"], metadata)
        save_render_output(
            render_id,
            storage_key=metadata["final_storage_key"],
            metadata=metadata,
            qc_report=report,
        )
        final_status = "WAITING_VIDEO_APPROVAL" if report["passed"] else "MANUAL_REVIEW"
        transition_render(
            render_id,
            final_status,
            error_code=None if report["passed"] else "VIDEO_QC_FAILED",
        )
        return {"qc_report": report, "status": final_status}

    graph = StateGraph(ProductionState)
    graph.add_node("plan", plan_scene)
    graph.add_node("voice", generate_voice_and_captions)
    graph.add_node("render", render_video)
    graph.add_node("qc", video_qc)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "voice")
    graph.add_edge("voice", "render")
    graph.add_edge("render", "qc")
    graph.add_edge("qc", END)
    return graph.compile(checkpointer=checkpointer)


def run_video_production(
    render_id: UUID, checkpointer: BaseCheckpointSaver | None = None
) -> dict:
    existing = current_render_state(render_id)
    if existing["status"] in {
        "WAITING_VIDEO_APPROVAL", "VIDEO_APPROVED", "VIDEO_REVISION_REQUESTED",
        "MANUAL_REVIEW", "FAILED",
    }:
        return {"status": existing["status"], "qc_report": existing["qc_report"]}
    graph = build_production_graph(checkpointer)
    state = {"render_id": str(render_id)}
    config = (
        {
            "configurable": {
                "thread_id": str(render_id),
                "checkpoint_ns": "production",
            }
        }
        if checkpointer is not None
        else None
    )
    result = graph.invoke(state, config=config)
    return {"status": result.get("status", "UNKNOWN"), "qc_report": result.get("qc_report", {})}
