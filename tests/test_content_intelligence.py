import pytest
from pydantic import ValidationError

from app.harness.permissions import Permission, has_permission
from app.intelligence.providers import MockContentIntelligenceProvider
from app.intelligence.qc import evaluate_qc
from app.intelligence.schemas import (
    FactCheckOutput,
    QCOutput,
    ResearchBriefOutput,
    ScriptOutput,
)


def test_mock_provider_is_explicit_and_does_not_invent_sources():
    provider = MockContentIntelligenceProvider()
    brief = provider.research(
        idea={"raw_idea": "test idea", "category": "test"},
        sources=provider.search("test query"),
        context={},
    )

    assert provider.mode == "mock"
    assert brief.claims == []
    assert "MOCK ONLY" in brief.warnings[0]
    assert provider.search("test query") == []


def test_qc_rejects_references_not_present_in_research_sources():
    script = ScriptOutput(
        title="A test title",
        angle="A test angle",
        hook="A test hook",
        beats=[
            {
                "label": "Intro",
                "narration": "A test narration",
                "estimated_seconds": 10,
                "source_urls": ["https://example.com/unfetched"],
            }
        ],
        cta="A test CTA",
        caption="A test caption",
        estimated_duration_seconds=10,
    )
    result = evaluate_qc(
        QCOutput(passed=True),
        script,
        FactCheckOutput(),
        known_source_urls=set(),
    )

    assert result.passed is False
    assert any("absent from the stored research sources" in item for item in result.findings)


def test_qc_rejects_unsupported_claims_even_if_provider_passes():
    script = ScriptOutput(
        title="A test title",
        angle="A test angle",
        hook="A test hook",
        beats=[{"label": "Intro", "narration": "A safe narration", "estimated_seconds": 10}],
        cta="A test CTA",
        caption="A test caption",
        estimated_duration_seconds=10,
    )
    result = evaluate_qc(
        QCOutput(passed=True),
        script,
        FactCheckOutput(unsupported_claims=["Unsupported claim"]),
        known_source_urls=set(),
    )

    assert result.passed is False
    assert result.unsupported_claims == ["Unsupported claim"]


def test_script_and_qc_roles_cannot_publish():
    assert not has_permission("script", Permission.PUBLISH)
    assert not has_permission("quality_control", Permission.PUBLISH)


def test_revision_request_requires_reviewer_feedback():
    with pytest.raises(ValidationError):
        from app.intelligence.schemas import ReviewSubmission

        ReviewSubmission(
            script_version=1,
            decision="REVISION_REQUESTED",
            submission_key="script-1-v1-revision",
        )

