from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class SourceCandidate(StrictModel):
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    publisher: str | None = Field(default=None, max_length=240)
    published_at: str | None = None
    evidence: str | None = Field(default=None, max_length=12000)
    metadata: dict = Field(default_factory=dict)


class SearchResult(StrictModel):
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    publisher: str | None = Field(default=None, max_length=240)
    published_at: str | None = None
    evidence: str = Field(min_length=1, max_length=6000)


class SearchResults(StrictModel):
    sources: list[SearchResult] = Field(default_factory=list, max_length=10)


class ResearchClaim(StrictModel):
    claim: str = Field(min_length=1, max_length=2000)
    source_urls: list[HttpUrl] = Field(default_factory=list)


class ResearchBriefOutput(StrictModel):
    summary: str = Field(min_length=1, max_length=12000)
    key_points: list[str] = Field(default_factory=list, max_length=30)
    claims: list[ResearchClaim] = Field(default_factory=list, max_length=50)
    open_questions: list[str] = Field(default_factory=list, max_length=30)
    warnings: list[str] = Field(default_factory=list, max_length=30)


class FactCheckOutput(StrictModel):
    supported_claims: list[str] = Field(default_factory=list, max_length=50)
    unsupported_claims: list[str] = Field(default_factory=list, max_length=50)
    warnings: list[str] = Field(default_factory=list, max_length=30)


class StrategyOutput(StrictModel):
    objective: str = Field(min_length=1, max_length=1000)
    angle: str = Field(min_length=1, max_length=2000)
    format: str = Field(min_length=1, max_length=80)
    audience_takeaway: str = Field(min_length=1, max_length=2000)
    storytelling_approach: str = Field(min_length=1, max_length=1000)


class ScriptBeat(StrictModel):
    label: str = Field(min_length=1, max_length=120)
    narration: str = Field(min_length=1, max_length=6000)
    estimated_seconds: int = Field(gt=0, le=900)
    source_urls: list[HttpUrl] = Field(default_factory=list, max_length=20)


class ScriptOutput(StrictModel):
    title: str = Field(min_length=1, max_length=240)
    angle: str = Field(min_length=1, max_length=2000)
    hook: str = Field(min_length=1, max_length=2000)
    beats: list[ScriptBeat] = Field(min_length=1, max_length=30)
    cta: str = Field(min_length=1, max_length=1000)
    caption: str = Field(min_length=1, max_length=3000)
    hashtags: list[str] = Field(default_factory=list, max_length=30)
    estimated_duration_seconds: int = Field(gt=0, le=900)
    reference_urls: list[HttpUrl] = Field(default_factory=list, max_length=50)
    provider_mode: Literal["live", "mock"] = "live"

    @model_validator(mode="after")
    def limit_review_sheet_payload(self):
        review_text_size = sum(
            len(value)
            for value in (
                self.title,
                self.angle,
                self.hook,
                self.cta,
                self.caption,
                *self.hashtags,
                *(beat.label + beat.narration for beat in self.beats),
                *(str(url) for url in self.reference_urls),
                *(str(url) for beat in self.beats for url in beat.source_urls),
            )
        )
        if review_text_size > 30000:
            raise ValueError("Script content is too large for the Google Sheets review surface")
        return self


class QCOutput(StrictModel):
    passed: bool
    findings: list[str] = Field(default_factory=list, max_length=50)
    unsupported_claims: list[str] = Field(default_factory=list, max_length=50)


class ReviewSubmission(StrictModel):
    script_version: int = Field(gt=0)
    decision: Literal["APPROVED", "REVISION_REQUESTED", "REJECTED"]
    reviewer: str | None = Field(default=None, max_length=160)
    feedback: str | None = Field(default=None, max_length=10000)
    submission_key: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def revision_requires_feedback(self):
        if self.decision == "REVISION_REQUESTED" and not (self.feedback or "").strip():
            raise ValueError("Feedback is required when requesting a revision")
        return self


class PendingScriptReview(StrictModel):
    script_id: str
    content_id: str
    version: int
    body: str
    structured_content: dict
    qc_report: dict
    mock: bool


class PendingScriptReviewsResponse(StrictModel):
    reviews: list[PendingScriptReview]


class ReviewResponse(StrictModel):
    status: str
    idempotent: bool = False
    workflow_id: str | None = None
