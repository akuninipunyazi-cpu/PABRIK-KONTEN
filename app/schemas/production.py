from pydantic import BaseModel, ConfigDict


class ProductionActionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_id: str
    render_id: str
    render_version: int
    status: str
    idempotent: bool = False


class PendingVideoReview(BaseModel):
    render_id: str
    render_version: int
    content_id: str
    script_id: str
    script_version: int
    preview_url: str
    duration_seconds: float | None
    resolution: str | None
    qc_report: dict


class PendingVideoReviewsResponse(BaseModel):
    reviews: list[PendingVideoReview]
