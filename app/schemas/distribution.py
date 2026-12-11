from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

TIKTOK_CONSENT = "By posting, you agree to TikTok's Music Usage Confirmation"
TIKTOK_BRANDED_CONTENT_CONSENT = (
    "By posting, you agree to TikTok's Branded Content Policy and Music Usage Confirmation."
)


class TikTokConnectResponse(BaseModel):
    authorization_url: str


class TikTokPrepareRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    render_version: int = Field(gt=0)


class TikTokPrepareResponse(BaseModel):
    publication_id: UUID
    content_id: UUID
    render_id: UUID
    render_version: int
    status: str
    idempotent: bool = False


class TikTokPublishApproval(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    render_version: int = Field(gt=0)
    decision: Literal["APPROVED", "CANCELLED"]
    caption: str = Field(default="", max_length=4400)
    privacy_level: str = Field(default="", max_length=80)
    allow_comments: bool = False
    allow_duet: bool = False
    allow_stitch: bool = False
    commercial_content_disclosure: bool = False
    brand_organic_toggle: bool = False
    brand_content_toggle: bool = False
    account_private_confirmed: bool = False
    content_policy_reviewed: bool = False
    consent: bool = False
    consent_text: str | None = None
    scheduled_at: datetime | None = None
    reviewer: str = Field(min_length=1, max_length=160)
    submission_key: str = Field(min_length=1, max_length=240)

    @field_validator("caption")
    @classmethod
    def tiktok_utf16_limit(cls, value: str) -> str:
        if len(value.encode("utf-16-le")) // 2 > 2200:
            raise ValueError("TikTok caption exceeds 2200 UTF-16 code units")
        return value

    @model_validator(mode="after")
    def require_posting_consent(self):
        if self.decision == "APPROVED":
            if not self.caption or not self.privacy_level:
                raise ValueError("Caption and privacy level are required for publication approval")
            if self.commercial_content_disclosure != (
                self.brand_organic_toggle or self.brand_content_toggle
            ):
                raise ValueError("Commercial content disclosure must match the selected promotion type")
            if self.brand_content_toggle and self.privacy_level == "SELF_ONLY":
                raise ValueError("Branded content cannot use private-only visibility")
            if not self.content_policy_reviewed:
                raise ValueError("Reviewer must confirm the TikTok content policy check")
            required_consent = (
                TIKTOK_BRANDED_CONTENT_CONSENT if self.brand_content_toggle else TIKTOK_CONSENT
            )
            if not self.consent or self.consent_text != required_consent:
                raise ValueError("Explicit TikTok music usage consent is required")
            if self.scheduled_at is not None and self.scheduled_at.tzinfo is None:
                raise ValueError("scheduled_at must include a timezone")
        return self


class TikTokPublicationItem(BaseModel):
    publication_id: UUID | None = None
    can_prepare: bool = False
    can_cancel: bool = False
    content_id: UUID
    render_id: UUID
    render_version: int
    preview_url: str
    status: str
    caption: str = ""
    scheduled_at: datetime | None = None
    approval_recorded: bool = False
    approved_by: str | None = None
    privacy_level: str | None = None
    allow_comments: bool = False
    allow_duet: bool = False
    allow_stitch: bool = False
    commercial_content_disclosure: bool = False
    brand_organic_toggle: bool = False
    brand_content_toggle: bool = False
    account_private_confirmed: bool = False
    content_policy_reviewed: bool = False
    consent: bool = False
    consent_text: str | None = None
    last_error_code: str | None = None
    platform_post_id: str | None = None
    publication_url: str | None = None


class TikTokPublicationList(BaseModel):
    account_display_name: str
    account_username: str | None = None
    privacy_level_options: list[str]
    max_video_post_duration_sec: int
    comment_disabled: bool
    duet_disabled: bool
    stitch_disabled: bool
    audited_client: bool
    candidates: list[TikTokPublicationItem]
    publications: list[TikTokPublicationItem]
