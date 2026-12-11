import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.harness.permissions import Permission, require_permission

logger = logging.getLogger("pabrik_konten.tools")


@dataclass(frozen=True)
class RegisteredTool:
    name: str
    permission: Permission
    function: Callable[..., Any]


class ToolRegistry:
    """Small explicit registry; unknown tools are denied by default."""

    def __init__(self) -> None:
        self._tools: dict[str, RegisteredTool] = {}

    def register(
        self, name: str, permission: Permission, function: Callable[..., Any]
    ) -> None:
        if name in self._tools:
            raise ValueError(f"Tool already registered: {name}")
        self._tools[name] = RegisteredTool(name, permission, function)

    def execute(self, name: str, role: str, **arguments: Any) -> Any:
        tool = self._tools.get(name)
        if tool is None:
            logger.warning(
                "tool_call_denied",
                extra={"event_data": {"tool_name": name, "role": role, "reason": "not_registered"}},
            )
            raise PermissionError(f"Tool is not registered: {name}")
        try:
            require_permission(role, tool.permission)
        except PermissionError:
            logger.warning(
                "tool_call_denied",
                extra={
                    "event_data": {
                        "tool_name": name,
                        "role": role,
                        "permission": tool.permission.value,
                    }
                },
            )
            raise
        try:
            result = tool.function(**arguments)
        except Exception as exc:
            logger.error(
                "tool_call_failed",
                extra={
                    "event_data": {
                        "tool_name": name,
                        "role": role,
                        "error_code": type(exc).__name__,
                    }
                },
            )
            raise
        logger.info(
            "tool_call_completed",
            extra={
                "event_data": {
                    "tool_name": name,
                    "role": role,
                    "permission": tool.permission.value,
                }
            },
        )
        return result
