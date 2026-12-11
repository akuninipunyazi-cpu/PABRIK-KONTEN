from app.intelligence.schemas import (
    FactCheckOutput,
    QCOutput,
    ResearchBriefOutput,
    ScriptOutput,
    SourceCandidate,
    StrategyOutput,
)


class MockContentIntelligenceProvider:
    """Clearly labeled, non-factual fixtures for local development only."""

    name = "mock"
    mode = "mock"
    model = None

    def search(self, query: str) -> list[SourceCandidate]:
        return []

    def research(
        self, *, idea: dict, sources: list[SourceCandidate], context: dict
    ) -> ResearchBriefOutput:
        return ResearchBriefOutput(
            summary=(
                "MOCK ONLY: external research was not performed. Treat the submitted idea "
                "as a prompt, not a verified fact."
            ),
            open_questions=[
                "Configure an approved research provider before real content production."
            ],
            warnings=["MOCK OUTPUT — no external sources were searched or verified."],
        )

    def fact_check(
        self, *, brief: ResearchBriefOutput, sources: list[SourceCandidate]
    ) -> FactCheckOutput:
        return FactCheckOutput(
            warnings=["MOCK ONLY: fact-checking was not performed; no factual claims are cleared."],
        )

    def strategy(
        self,
        *,
        idea: dict,
        brief: ResearchBriefOutput,
        fact_check: FactCheckOutput,
        context: dict,
    ) -> StrategyOutput:
        return StrategyOutput(
            objective="Fixture for workflow integration testing",
            angle="Present the submitted idea as an open question without adding factual claims.",
            format="MOCK_ONLY",
            audience_takeaway="A test fixture does not establish a real audience takeaway.",
            storytelling_approach="Clearly labeled demonstration structure.",
        )

    def write_script(
        self,
        *,
        idea: dict,
        strategy: StrategyOutput,
        brief: ResearchBriefOutput,
        feedback: str | None,
        context: dict,
    ) -> ScriptOutput:
        idea_text = idea["raw_idea"][:1200]
        return ScriptOutput(
            title="[MOCK TEST ONLY] " + idea_text[:180],
            angle=strategy.angle,
            hook="[MOCK TEST ONLY] Apa hal utama yang ingin kita pahami dari ide ini?",
            beats=[
                {
                    "label": "Pembuka",
                    "narration": "[MOCK TEST ONLY] Ide yang diajukan adalah: " + idea_text,
                    "estimated_seconds": 8,
                    "source_urls": [],
                },
                {
                    "label": "Penutup",
                    "narration": (
                        "[MOCK TEST ONLY] Tinjau dan lengkapi dengan riset sebelum digunakan."
                    ),
                    "estimated_seconds": 7,
                    "source_urls": [],
                },
            ],
            cta="[MOCK TEST ONLY] Berikan masukan pada draft uji ini.",
            caption="[MOCK TEST ONLY] Draft integrasi; belum siap diproduksi.",
            hashtags=[],
            estimated_duration_seconds=15,
            reference_urls=[],
            provider_mode="mock",
        )

    def quality_check(
        self, *, script: ScriptOutput, brief: ResearchBriefOutput, context: dict
    ) -> QCOutput:
        return QCOutput(passed=True, findings=[], unsupported_claims=[])
