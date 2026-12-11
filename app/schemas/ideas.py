from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class IdeaWebhookRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    spreadsheet_id: str | None = Field(default=None, min_length=1, max_length=180)
    sheet_id: int = Field(gt=0)
    row_id: int = Field(gt=1)
    idea_id: str | None = Field(default=None, max_length=120)
    idea: str = Field(min_length=3, max_length=10000)
    category: str = Field(min_length=1, max_length=160)
    target_audience: str = Field(min_length=1, max_length=1000)
    domain_knowledge: str | None = Field(default=None, max_length=10000)

    @field_validator("idea", "category", "target_audience")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be blank")
        return value


class IdeaWebhookResponse(BaseModel):
    content_id: UUID
    workflow_id: UUID
    status: str
    idempotent: bool = False


class ContentStatusResponse(BaseModel):
    content_id: UUID
    status: str
    workflow_status: str
    error_code: str | None = None


