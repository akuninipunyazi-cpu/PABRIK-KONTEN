from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator


class AnalyticsAccountUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    platform: Literal["INSTAGRAM", "YOUTUBE", "FACEBOOK"]
    account_id: str = Field(min_length=1, max_length=240)
    display_name: str | None = Field(default=None, max_length=240)
    access_token: SecretStr = Field(min_length=1)
    refresh_token: SecretStr | None = None
    token_expires_at: datetime | None = None
    scopes: list[str] = Field(default_factory=list, max_length=80)

    @field_validator("token_expires_at")
    @classmethod
    def timezone_required(cls, value: datetime | None) -> datetime | None:
        if value is not None and value.tzinfo is None:
            raise ValueError("token_expires_at must include a timezone")
        return value


class AnalyticsAccountResponse(BaseModel):
    platform: str
    account_id: str
    display_name: str | None = None
    status: str
    token_expires_at: datetime | None = None
    scopes: list[str] = Field(default_factory=list)


class AnalyticsAccountList(BaseModel):
    accounts: list[AnalyticsAccountResponse]


class AnalyticsAccountWriteResponse(BaseModel):
    platform: str
    account_id: str
    status: str
    credentials_stored: bool

