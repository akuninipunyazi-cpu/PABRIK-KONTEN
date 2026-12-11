from __future__ import annotations

from uuid import UUID

from app.config.settings import Settings
from app.harness.permissions import Permission
from app.harness.tool_registry import ToolRegistry
from app.production.renderer import remove_render_file, render_to_file
from app.production.schemas import ProductionPlan
from app.production.storage import ObjectStorage


def build_production_tool_registry(settings: Settings) -> ToolRegistry:
    """Register the constrained Remotion authoring and rendering tools."""
    registry = ToolRegistry()

    def validate_composition(*, plan: dict) -> dict:
        validated = ProductionPlan.model_validate(plan)
        return validated.model_dump(mode="json")

    def render_video(*, plan: dict, render_id: str) -> dict:
        validated = ProductionPlan.model_validate(plan)
        canonical_render_id = str(UUID(render_id))
        storage = ObjectStorage(settings)
        render_plan = validated.model_dump(mode="json")
        for scene in render_plan["scenes"]:
            scene["audio_url"] = storage.signed_url(
                scene["audio_storage_key"], public=False, expires=3600
            )

        local_file, metadata = render_to_file(settings, render_plan)
        final_key = f"content/{validated.content_id}/renders/{canonical_render_id}/final.mp4"
        try:
            storage.put_file(final_key, local_file, "video/mp4")
        finally:
            remove_render_file(local_file)
        return {
            "plan": render_plan,
            "metadata": {**metadata, "final_storage_key": final_key},
        }

    registry.register(
        "remotion.validate_composition",
        Permission.REMOTION_AUTHOR,
        validate_composition,
    )
    registry.register("remotion.render_video", Permission.REMOTION_RENDER, render_video)
    return registry
