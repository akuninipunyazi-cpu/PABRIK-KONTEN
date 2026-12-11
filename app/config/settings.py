from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
        env_ignore_empty=True,
    )

    app_name: str = "Pabrik Konten API"
    environment: str = "local"
    database_url: str = (
        "postgresql+psycopg://pabrik_konten:local-only@localhost:5433/pabrik_konten"
    )
    langgraph_database_url: str | None = None
    redis_url: str = "redis://localhost:6380/0"
    webhook_secret: SecretStr = SecretStr("")
    google_sheets_spreadsheet_id: str | None = None
    outbox_poll_interval_seconds: float = 1.0
    outbox_batch_size: int = 25
    default_brand_id: str = Field(default="default", min_length=1, max_length=80)
    workflow_lease_seconds: int = 3600
    celery_visibility_timeout_seconds: int = 4200
    content_intelligence_mode: Literal["disabled", "mock", "live"] = "disabled"
    content_intelligence_provider: str = "openai"
    content_intelligence_fallback_provider: str | None = None
    openai_api_key: SecretStr | None = None
    openai_model: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_search_context_size: Literal["low", "medium", "high"] = "medium"
    openai_max_search_results: int = Field(default=8, ge=1, le=10)
    openai_max_output_tokens: int = Field(default=5000, ge=256, le=12000)
    openai_timeout_seconds: float = Field(default=120, gt=0, le=600)
    openai_input_cost_per_million_usd: float | None = Field(default=None, ge=0)
    openai_output_cost_per_million_usd: float | None = Field(default=None, ge=0)
    production_mode: Literal["disabled", "live"] = "disabled"
    distribution_mode: Literal["disabled", "live"] = "disabled"
    tiktok_client_key: str | None = None
    tiktok_client_secret: SecretStr | None = None
    tiktok_redirect_uri: str | None = None
    tiktok_token_encryption_key: SecretStr | None = None
    tiktok_client_audited: bool = False
    tiktok_status_poll_seconds: int = Field(default=60, ge=15, le=3600)
    analytics_mode: Literal["disabled", "live"] = "disabled"
    analytics_snapshot_stages: str = "1h,24h,3d,7d"
    analytics_retry_max_attempts: int = Field(default=5, ge=1, le=12)
    analytics_retry_base_seconds: int = Field(default=60, ge=5, le=3600)
    analytics_request_timeout_seconds: float = Field(default=30, gt=0, le=180)
    meta_graph_api_version: str = "v27.0"
    meta_app_id: str | None = None
    meta_app_secret: SecretStr | None = None
    youtube_client_id: str | None = None
    youtube_client_secret: SecretStr | None = None
    analytics_sync_batch_size: int = Field(default=1000, ge=1, le=5000)
    analytics_schedule_poll_seconds: int = Field(default=30, ge=5, le=3600)
    learning_mode: Literal["disabled", "live"] = "disabled"
    learning_min_samples_per_platform: int = Field(default=100, ge=100, le=100000)
    learning_min_group_size: int = Field(default=3, ge=3, le=1000)
    learning_min_model_improvement_pct: float = Field(default=0.10, ge=0, le=1)
    learning_lookback_days: int = Field(default=365, ge=7, le=3650)
    learning_schedule_poll_seconds: int = Field(default=300, ge=30, le=3600)
    learning_retry_max_attempts: int = Field(default=3, ge=1, le=10)
    learning_retry_base_seconds: int = Field(default=60, ge=5, le=3600)
    learning_reviewer_emails: str = ""
    elevenlabs_api_key: SecretStr | None = None
    elevenlabs_voice_id: str | None = None
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    elevenlabs_timeout_seconds: float = Field(default=180, gt=0, le=600)
    minio_endpoint: str = "http://minio:9000"
    minio_public_endpoint: str = "http://localhost:9000"
    minio_access_key: SecretStr | None = None
    minio_secret_key: SecretStr | None = None
    minio_bucket: str = "pabrik-konten"
    minio_region: str = "us-east-1"
    video_renderer_url: str = "http://video-renderer:8080"
    video_renderer_token: SecretStr | None = None
    video_preview_ttl_seconds: int = Field(default=604800, ge=60, le=2592000)

    @property
    def checkpoint_database_url(self) -> str:
        if self.langgraph_database_url:
            return self.langgraph_database_url
        return make_url(self.database_url).set(drivername="postgresql").render_as_string(
            hide_password=False
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
