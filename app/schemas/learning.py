from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LearningRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    idempotency_key: str | None = Field(default=None, min_length=1, max_length=160)
    period_start: datetime | None = None
    period_end: datetime | None = None

    @model_validator(mode="after")
    def validate_period(self) -> "LearningRunRequest":
        if self.period_start is not None and self.period_start.tzinfo is None:
            raise ValueError("period_start must include a timezone")
        if self.period_end is not None and self.period_end.tzinfo is None:
            raise ValueError("period_end must include a timezone")
        if self.period_start and self.period_end and self.period_start >= self.period_end:
            raise ValueError("period_start must be earlier than period_end")
        return self


class LearningRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    idempotency_key: str
    requested_by: str
    status: str
    attempt_count: int
    period_start: datetime | None
    period_end: datetime
    eligible_by_platform: dict[str, int]
    excluded_by_platform: dict[str, dict[str, int]]
    result_summary: dict
    error_code: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class LearningRecommendationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    created_at: datetime
    platform: str
    category: str
    content_format: str | None
    suggested_idea: str
    target_audience: str
    rationale: str
    evidence_json: dict
    sample_size: int
    analysis_period: str
    model_version: str
    confidence: float | None
    caveats: str
    decision: str
    reviewer: str | None
    rejection_reason: str | None
    reviewed_at: datetime | None
    content_id: UUID | None


class LearningRecommendationList(BaseModel):
    recommendations: list[LearningRecommendationResponse]


class LearningRecommendationDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Literal["ACCEPTED", "REJECTED"]
    reviewer: str = Field(min_length=3, max_length=160)
    reason: str | None = Field(default=None, max_length=5000)
    spreadsheet_id: str | None = Field(default=None, min_length=1, max_length=180)
    sheet_id: int | None = Field(default=None, gt=0)
    row_id: int | None = Field(default=None, gt=1)
    idea: str | None = Field(default=None, min_length=3, max_length=10000)
    category: str | None = Field(default=None, min_length=1, max_length=160)
    target_audience: str | None = Field(default=None, min_length=1, max_length=1000)
    domain_knowledge: str | None = Field(default=None, max_length=10000)

    @model_validator(mode="after")
    def validate_acceptance_fields(self) -> "LearningRecommendationDecision":
        if not self.reviewer.strip():
            raise ValueError("A reviewer identity is required")
        if self.decision == "ACCEPTED":
            required = {
                "spreadsheet_id": self.spreadsheet_id,
                "sheet_id": self.sheet_id,
                "row_id": self.row_id,
                "idea": self.idea,
                "category": self.category,
                "target_audience": self.target_audience,
            }
            missing = [name for name, value in required.items() if value is None or value == ""]
            if missing:
                raise ValueError(f"Accepted recommendations require: {', '.join(missing)}")
        return self


class LearningRecommendationDecisionResponse(BaseModel):
    recommendation_id: UUID
    decision: str
    content_id: UUID | None = None
    workflow_id: UUID | None = None
    reviewed_at: datetime | None = None
    idempotent: bool = False
