from app.harness.permissions import Permission
from app.harness.tool_registry import ToolRegistry
from app.intelligence.providers import ContentIntelligenceProvider


def build_intelligence_tool_registry(provider: ContentIntelligenceProvider) -> ToolRegistry:
    registry = ToolRegistry()
    registry.register("research.search", Permission.RESEARCH_SEARCH, provider.search)
    registry.register("research.synthesize", Permission.RESEARCH_SYNTHESIZE, provider.research)
    registry.register("research.fact_check", Permission.FACT_CHECK, provider.fact_check)
    registry.register("strategy.create", Permission.STRATEGY_CREATE, provider.strategy)
    registry.register("script.generate", Permission.SCRIPT_GENERATE, provider.write_script)
    registry.register("script.quality_check", Permission.SCRIPT_QC, provider.quality_check)
    return registry
