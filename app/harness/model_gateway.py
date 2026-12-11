from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

logger = logging.getLogger("pabrik_konten.model_gateway")


class ModelProviderNotConfigured(RuntimeError):
    pass


ProviderFactory = Callable[[Any], Any]


class ModelGateway:
    """Explicit provider registry for Harness-managed model adapters."""

    def __init__(self) -> None:
        self._providers: dict[str, ProviderFactory] = {}

    def register_provider(self, name: str, factory: ProviderFactory) -> None:
        normalized = name.strip().lower()
        if not normalized:
            raise ValueError("Provider name is required")
        if normalized in self._providers:
            raise ValueError(f"Model provider is already registered: {normalized}")
        self._providers[normalized] = factory

    def create_provider(self, name: str, settings: Any) -> Any:
        normalized = name.strip().lower()
        factory = self._providers.get(normalized)
        if factory is None:
            logger.warning(
                "model_provider_unavailable",
                extra={"event_data": {"provider": normalized}},
            )
            raise ModelProviderNotConfigured(
                f"Model provider {normalized!r} is not registered"
            )
        try:
            provider = factory(settings)
        except Exception as exc:
            logger.error(
                "model_provider_initialization_failed",
                extra={"event_data": {
                    "provider": normalized,
                    "error_code": type(exc).__name__,
                }},
            )
            raise
        logger.info(
            "model_provider_selected",
            extra={"event_data": {
                "provider": normalized,
                "model": getattr(provider, "model", None),
            }},
        )
        return provider

    def create_provider_chain(
        self, primary_name: str, fallback_name: str | None, settings: Any
    ) -> Any:
        primary = self.create_provider(primary_name, settings)
        if not fallback_name:
            return primary
        if fallback_name.strip().lower() == primary_name.strip().lower():
            raise ModelProviderNotConfigured(
                "Primary and fallback model providers must be different"
            )
        fallback = self.create_provider(fallback_name, settings)
        return _FallbackProvider(primary, fallback)

    def generate_structured(
        self,
        name: str,
        settings: Any,
        *,
        instructions: str,
        payload: dict[str, Any],
        output_type: type,
        max_output_tokens: int | None = None,
    ) -> tuple[Any, Any]:
        provider = self.create_provider_chain(
            name,
            getattr(settings, "content_intelligence_fallback_provider", None),
            settings,
        )
        generate = getattr(provider, "generate_structured", None)
        if not callable(generate):
            raise ModelProviderNotConfigured(
                f"Model provider {name!r} does not support structured generation"
            )
        result = generate(
            instructions=instructions,
            payload=payload,
            output_type=output_type,
            max_output_tokens=max_output_tokens,
        )
        return result, provider


class _FallbackProvider:
    def __init__(self, primary: Any, fallback: Any) -> None:
        self._primary = primary
        self._fallback = fallback
        self._current = primary

    def __getattr__(self, name: str) -> Any:
        value = getattr(self._current, name)
        if not callable(value):
            return value

        def invoke(*args: Any, **kwargs: Any) -> Any:
            try:
                return getattr(self._current, name)(*args, **kwargs)
            except Exception as exc:
                if self._current is self._fallback or getattr(exc, "retryable", False) is not True:
                    raise
                logger.warning(
                    "model_provider_fallback",
                    extra={"event_data": {
                        "primary_provider": getattr(self._primary, "name", None),
                        "fallback_provider": getattr(self._fallback, "name", None),
                        "error_code": type(exc).__name__,
                    }},
                )
                self._current = self._fallback
                return getattr(self._current, name)(*args, **kwargs)

        return invoke

    @property
    def usage(self) -> dict[str, int | None]:
        values: dict[str, list[int]] = {"input_tokens": [], "output_tokens": []}
        for provider in (self._primary, self._fallback):
            usage = getattr(provider, "usage", {})
            for key in values:
                value = usage.get(key)
                if value is not None:
                    values[key].append(int(value))
        return {
            key: sum(items) if items else None
            for key, items in values.items()
        }

    @property
    def duration_ms(self) -> int:
        return sum(
            int(getattr(provider, "duration_ms", 0) or 0)
            for provider in (self._primary, self._fallback)
        )
