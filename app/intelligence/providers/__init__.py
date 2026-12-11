from app.config.settings import Settings, get_settings
from app.harness.model_gateway import ModelGateway, ModelProviderNotConfigured

from .base import (
    ContentIntelligenceProvider,
    ProviderNotConfigured,
    ProviderRequestFailed,
)
from .mock import MockContentIntelligenceProvider
from .openai_responses import OpenAIResponsesContentProvider

model_gateway = ModelGateway()
model_gateway.register_provider("openai", OpenAIResponsesContentProvider)


def get_content_provider(
    mode: str, settings: Settings | None = None
) -> ContentIntelligenceProvider:
    active_settings = settings or get_settings()
    if mode == "mock":
        return MockContentIntelligenceProvider()
    if mode == "live":
        try:
            return model_gateway.create_provider_chain(
                active_settings.content_intelligence_provider,
                active_settings.content_intelligence_fallback_provider,
                active_settings,
            )
        except ModelProviderNotConfigured as exc:
            raise ProviderNotConfigured("Configured content model provider is unavailable") from exc
    raise ProviderNotConfigured("Content intelligence is disabled")


__all__ = [
    "ContentIntelligenceProvider",
    "MockContentIntelligenceProvider",
    "OpenAIResponsesContentProvider",
    "ProviderNotConfigured",
    "ProviderRequestFailed",
    "get_content_provider",
]
