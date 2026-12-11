from app.harness.permissions import Permission
from app.harness.tool_registry import ToolRegistry


def validate_idea_fields(
    *, raw_idea: str, category: str, target_audience: str
) -> dict[str, bool | str | None]:
    missing = [
        name
        for name, value in (
            ("raw_idea", raw_idea),
            ("category", category),
            ("target_audience", target_audience),
        )
        if not value.strip()
    ]
    if missing:
        return {
            "valid": False,
            "error_code": "MISSING_" + "_".join(name.upper() for name in missing),
        }
    return {"valid": True, "error_code": None}


def build_default_tool_registry() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(
        "ideas.validate",
        Permission.IDEA_VALIDATE,
        validate_idea_fields,
    )
    return registry
