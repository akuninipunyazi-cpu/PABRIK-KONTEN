import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

from app.config.settings import get_settings

logger = logging.getLogger(__name__)
BRAND_PROFILE_PATH = Path(__file__).with_name("brand_profile.toml")


@dataclass(frozen=True)
class BrandContext:
    brand_id: str = "default"
    brand_name: str | None = None
    mission: str | None = None
    niche: str | None = None
    language: str | None = None
    persona: str | None = None
    tone: str | None = None
    target_audience: str | None = None
    storytelling: str | None = None
    avoid: str | None = None
    content_objective: str | None = None
    preferred_format: str | None = None
    minimum_duration_seconds: int | None = None
    target_duration_seconds: int | None = None
    aspect_ratio: str | None = None
    resolution_width: int | None = None
    resolution_height: int | None = None
    cta_guidance: str | None = None
    citation_policy: str | None = None
    asset_rights: str | None = None
    human_approval_policy: str | None = None
    quality_rubric: str | None = None
    approved: bool = False

    @property
    def ready(self) -> bool:
        required = (
            self.brand_name,
            self.mission,
            self.niche,
            self.language,
            self.tone,
            self.target_audience,
            self.avoid,
            self.preferred_format,
            self.cta_guidance,
            self.quality_rubric,
        )
        duration_values_valid = (
            type(self.minimum_duration_seconds) is int
            and type(self.target_duration_seconds) is int
            and 1 <= self.minimum_duration_seconds <= self.target_duration_seconds <= 900
        )
        resolution_values_valid = (
            type(self.resolution_width) is int
            and type(self.resolution_height) is int
            and self.resolution_width > 0
            and self.resolution_height > 0
        )
        return (
            self.approved
            and all(value and value.strip() for value in required)
            and duration_values_valid
            and bool(self.aspect_ratio)
            and resolution_values_valid
        )


def _section(profile: dict, key: str) -> dict:
    value = profile.get(key, {})
    return value if isinstance(value, dict) else {}


def _optional_text(section: dict, key: str) -> str | None:
    value = section.get(key)
    if not isinstance(value, str):
        return None
    return value.strip() or None


def _optional_int(section: dict, key: str) -> int | None:
    value = section.get(key)
    return value if type(value) is int else None


def resolve_brand_id(
    requested_brand_id: str | None = None,
    *,
    authorized_brand_ids: frozenset[str] | None = None,
) -> str:
    """Resolve brand scope from trusted configuration and an explicit allow-list."""
    configured_default = get_settings().default_brand_id
    brand_id = requested_brand_id or configured_default
    allowed = (
        frozenset({configured_default})
        if authorized_brand_ids is None
        else authorized_brand_ids
    )
    if brand_id not in allowed or brand_id != configured_default:
        raise PermissionError("Brand context is not authorized or configured")
    return brand_id


def load_brand_profile(brand_id: str | None = None) -> BrandContext:
    """Load the structured brand profile owned by the harness context layer."""
    resolved_brand_id = resolve_brand_id(brand_id)
    try:
        profile = tomllib.loads(BRAND_PROFILE_PATH.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        logger.error(
            "brand_profile_load_failed",
            extra={"event_data": {"error_code": type(exc).__name__}},
        )
        return BrandContext(brand_id=resolved_brand_id)

    identity = _section(profile, "identity")
    voice = _section(profile, "voice")
    content = _section(profile, "content")
    standards = _section(profile, "standards")
    approval = _section(profile, "approval")
    return BrandContext(
        brand_id=resolved_brand_id,
        brand_name=_optional_text(identity, "brand_name"),
        mission=_optional_text(identity, "mission"),
        niche=_optional_text(identity, "niche"),
        language=_optional_text(voice, "language"),
        persona=_optional_text(voice, "persona"),
        tone=_optional_text(voice, "tone"),
        target_audience=_optional_text(identity, "target_audience"),
        storytelling=_optional_text(voice, "storytelling"),
        avoid=_optional_text(voice, "avoid"),
        content_objective=_optional_text(content, "objective"),
        preferred_format=_optional_text(content, "preferred_format"),
        minimum_duration_seconds=_optional_int(content, "duration_min_seconds"),
        target_duration_seconds=_optional_int(content, "duration_max_seconds"),
        aspect_ratio=_optional_text(content, "aspect_ratio"),
        resolution_width=_optional_int(content, "resolution_width"),
        resolution_height=_optional_int(content, "resolution_height"),
        cta_guidance=_optional_text(content, "cta_guidance"),
        citation_policy=_optional_text(standards, "citation_policy"),
        asset_rights=_optional_text(standards, "asset_rights"),
        human_approval_policy=_optional_text(standards, "human_approval_policy"),
        quality_rubric=_optional_text(standards, "quality_rubric"),
        approved=approval.get("approved") is True,
    )


def brand_guidelines_ready() -> bool:
    return load_brand_profile().ready


def load_brand_context(brand_id: str | None = None) -> BrandContext:
    """Expose only a complete, explicitly approved profile to model context."""
    profile = load_brand_profile(brand_id)
    return profile if profile.ready else BrandContext(brand_id=profile.brand_id)
