from app.config.settings import Settings
from app.harness.permissions import Permission
from app.harness.tool_registry import ToolRegistry
from app.services.distribution import (
    check_tiktok_post_status,
    execute_tiktok_direct_post,
    render_tiktok_variant,
)


def build_distribution_tool_registry(settings: Settings) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        "tiktok.prepare_variant",
        Permission.PUBLISH,
        lambda *, publication_id: render_tiktok_variant(publication_id, settings),
    )
    registry.register(
        "tiktok.direct_post",
        Permission.PUBLISH,
        lambda *, publication_id: execute_tiktok_direct_post(publication_id, settings),
    )
    registry.register(
        "tiktok.fetch_status",
        Permission.PUBLISH,
        lambda *, publication_id: check_tiktok_post_status(publication_id, settings),
    )
    return registry
