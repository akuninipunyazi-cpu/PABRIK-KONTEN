from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class RemotionElement(StrictModel):
    """A safe visual primitive that the Remotion composition can render."""

    kind: Literal["TEXT", "RECTANGLE", "CIRCLE", "LINE"]
    text: str | None = Field(default=None, max_length=220)
    x_percent: float = Field(default=8, ge=0, le=100)
    y_percent: float = Field(default=12, ge=0, le=76)
    width_percent: float = Field(default=84, gt=0, le=100)
    height_percent: float = Field(default=10, gt=0, le=70)
    font_size: int = Field(default=44, ge=16, le=132)
    font_weight: Literal[400, 600, 700, 800] = 700
    align: Literal["LEFT", "CENTER", "RIGHT"] = "LEFT"
    color: Literal["FOREGROUND", "MUTED", "ACCENT", "BACKGROUND"] = "FOREGROUND"
    animation: Literal["NONE", "FADE_UP", "SLIDE_LEFT", "SCALE_IN"] = "FADE_UP"
    delay_frames: int = Field(default=0, ge=0, le=90)
    opacity: float = Field(default=1, ge=0, le=1)
    rotation_degrees: int = Field(default=0, ge=-180, le=180)

    @model_validator(mode="after")
    def validate_visual_primitive(self):
        if self.kind == "TEXT" and not (self.text or "").strip():
            raise ValueError("TEXT elements require text")
        if self.kind != "TEXT" and self.text is not None:
            raise ValueError("Only TEXT elements may contain text")
        return self


class RemotionSceneComposition(StrictModel):
    background: Literal["DARK_GRADIENT", "WARM_GRADIENT", "TEAL_GRID", "PAPER"]
    transition_in: Literal["CUT", "FADE", "ZOOM"] = "FADE"
    transition_frames: int = Field(default=12, ge=0, le=30)
    elements: list[RemotionElement] = Field(min_length=2, max_length=12)

    @model_validator(mode="after")
    def keep_elements_in_safe_area(self):
        for element in self.elements:
            if element.x_percent + element.width_percent > 100:
                raise ValueError("Remotion elements must stay within the horizontal canvas")
            if element.y_percent + element.height_percent > 76:
                raise ValueError("Remotion elements must stay above the subtitle safe area")
        return self


class RemotionCompositionOutput(StrictModel):
    palette: Literal["CYAN", "AMBER", "LIME", "PURPLE"]
    font_style: Literal["SANS", "EDITORIAL", "MONO"]
    scenes: list[RemotionSceneComposition] = Field(min_length=1, max_length=30)


class SubtitleSegment(StrictModel):
    start_frame: int = Field(ge=0)
    end_frame: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=120)

    @model_validator(mode="after")
    def valid_time_range(self):
        if self.end_frame <= self.start_frame:
            raise ValueError("Subtitle end_frame must follow start_frame")
        return self


class ProductionScene(StrictModel):
    index: int = Field(ge=0)
    narration: str = Field(min_length=1, max_length=6000)
    composition: RemotionSceneComposition
    source_urls: list[str] = Field(default_factory=list, max_length=20)
    duration_seconds: float | None = Field(default=None, gt=0)
    duration_frames: int | None = Field(default=None, gt=0)
    start_frame: int = Field(default=0, ge=0)
    audio_storage_key: str | None = None
    subtitle_storage_key: str | None = None
    audio_url: str | None = None
    subtitles: list[SubtitleSegment] = Field(default_factory=list)


class ProductionPlan(StrictModel):
    content_id: str
    script_id: str
    script_version: int = Field(gt=0)
    render_version: int = Field(gt=0)
    brand_name: str = Field(min_length=1, max_length=160)
    language: str
    palette: Literal["CYAN", "AMBER", "LIME", "PURPLE"]
    font_style: Literal["SANS", "EDITORIAL", "MONO"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    fps: int = Field(gt=0, le=60)
    min_duration_seconds: int = Field(gt=0)
    max_duration_seconds: int = Field(gt=0)
    scenes: list[ProductionScene] = Field(min_length=1, max_length=30)
    total_frames: int | None = Field(default=None, gt=0)
    reviewer_feedback: str | None = None

    @model_validator(mode="after")
    def duration_range(self):
        if self.max_duration_seconds < self.min_duration_seconds:
            raise ValueError("Maximum duration must be at least the minimum duration")
        return self


class VideoReviewSubmission(StrictModel):
    render_version: int = Field(gt=0)
    decision: Literal["APPROVED", "REVISION_REQUESTED", "REJECTED"]
    reviewer: str | None = Field(default=None, max_length=160)
    feedback: str | None = Field(default=None, max_length=10000)
    submission_key: str = Field(min_length=1, max_length=240)

    @model_validator(mode="after")
    def revision_requires_feedback(self):
        if self.decision == "REVISION_REQUESTED" and not (self.feedback or "").strip():
            raise ValueError("Feedback is required when requesting a video revision")
        return self
