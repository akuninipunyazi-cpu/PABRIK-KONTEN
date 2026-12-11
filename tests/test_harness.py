import pytest

from app.harness.default_tools import build_default_tool_registry
from app.harness.permissions import Permission, has_permission, require_permission


def test_unknown_role_has_no_permissions():
    assert not has_permission("unknown-agent", Permission.PUBLISH)
    with pytest.raises(PermissionError):
        require_permission("unknown-agent", Permission.PUBLISH)


def test_ideation_tool_registry_allows_validation_only():
    registry = build_default_tool_registry()
    result = registry.execute(
        "ideas.validate",
        role="ideation",
        raw_idea="A concrete idea",
        category="Education",
        target_audience="Learners",
    )
    assert result == {"valid": True, "error_code": None}
    with pytest.raises(PermissionError):
        registry.execute(
            "ideas.validate",
            role="research",
            raw_idea="",
            category="",
            target_audience="",
        )


def test_unregistered_tool_is_denied():
    registry = build_default_tool_registry()
    with pytest.raises(PermissionError):
        registry.execute("content.publish", role="distribution")
