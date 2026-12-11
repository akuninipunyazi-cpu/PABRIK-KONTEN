from __future__ import annotations

from typing import Protocol

from app.intelligence.schemas import (
    FactCheckOutput,
    QCOutput,
    ResearchBriefOutput,
    ScriptOutput,
    SourceCandidate,
    StrategyOutput,
)


class ProviderNotConfigured(RuntimeError):
    pass


class ProviderRequestFailed(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


class ContentIntelligenceProvider(Protocol):
    name: str
    mode: str
    model: str | None

    def search(self, query: str) -> list[SourceCandidate]: ...

    def research(
        self, *, idea: dict, sources: list[SourceCandidate], context: dict
    ) -> ResearchBriefOutput: ...

    def fact_check(
        self, *, brief: ResearchBriefOutput, sources: list[SourceCandidate]
    ) -> FactCheckOutput: ...

    def strategy(
        self,
        *,
        idea: dict,
        brief: ResearchBriefOutput,
        fact_check: FactCheckOutput,
        context: dict,
    ) -> StrategyOutput: ...

    def write_script(
        self,
        *,
        idea: dict,
        strategy: StrategyOutput,
        brief: ResearchBriefOutput,
        feedback: str | None,
        context: dict,
    ) -> ScriptOutput: ...

    def quality_check(
        self, *, script: ScriptOutput, brief: ResearchBriefOutput, context: dict
    ) -> QCOutput: ...
