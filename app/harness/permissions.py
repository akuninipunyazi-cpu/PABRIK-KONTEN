from enum import StrEnum


class Permission(StrEnum):
    IDEA_READ = "idea:read"
    IDEA_VALIDATE = "idea:validate"
    IDEA_STATUS_WRITE = "idea:status:write"
    SCRIPT_WRITE = "script:write"
    PUBLISH = "content:publish"
    RESEARCH_SEARCH = "research:search"
    RESEARCH_SYNTHESIZE = "research:synthesize"
    FACT_CHECK = "research:fact_check"
    STRATEGY_CREATE = "strategy:create"
    SCRIPT_GENERATE = "script:generate"
    SCRIPT_QC = "script:quality_check"
    REMOTION_AUTHOR = "remotion:author"
    REMOTION_RENDER = "remotion:render"
    ANALYTICS_READ = "analytics:read"
    ANALYTICS_FETCH = "analytics:fetch"
    ANALYTICS_WRITE = "analytics:write"
    LEARNING_ANALYZE = "learning:analyze"
    LEARNING_WRITE = "learning:write"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "ideation": frozenset(
        {Permission.IDEA_READ, Permission.IDEA_VALIDATE, Permission.IDEA_STATUS_WRITE}
    ),
    "research": frozenset({Permission.IDEA_READ, Permission.RESEARCH_SEARCH, Permission.RESEARCH_SYNTHESIZE}),
    "fact_checker": frozenset({Permission.IDEA_READ, Permission.FACT_CHECK}),
    "strategist": frozenset({Permission.IDEA_READ, Permission.STRATEGY_CREATE}),
    "script": frozenset({Permission.IDEA_READ, Permission.SCRIPT_WRITE, Permission.SCRIPT_GENERATE}),
    "quality_control": frozenset({Permission.IDEA_READ, Permission.SCRIPT_QC}),
    "production": frozenset(
        {Permission.IDEA_READ, Permission.REMOTION_AUTHOR, Permission.REMOTION_RENDER}
    ),
    "distribution": frozenset({Permission.IDEA_READ, Permission.PUBLISH}),
    "analytics_agent": frozenset(
        {Permission.ANALYTICS_READ, Permission.ANALYTICS_FETCH, Permission.ANALYTICS_WRITE}
    ),
    "learning_agent": frozenset(
        {Permission.ANALYTICS_READ, Permission.LEARNING_ANALYZE, Permission.LEARNING_WRITE}
    ),
}


def has_permission(role: str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, frozenset())


def require_permission(role: str, permission: Permission) -> None:
    if not has_permission(role, permission):
        raise PermissionError(f"Role {role!r} is not allowed to use {permission.value}")
