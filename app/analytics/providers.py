from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import select

from app.config.settings import Settings
from app.db.models import AnalyticsAccount, Publication, TikTokAccount
from app.db.session import SessionLocal
from app.distribution.security import decrypt_token, encrypt_token
from app.distribution.tiktok import TikTokApiError, TikTokClient


class AnalyticsProviderError(RuntimeError):
    def __init__(self, code: str, *, retryable: bool = False, reauth: bool = False) -> None:
        super().__init__(code)
        self.code = code[:120]
        self.retryable = retryable
        self.reauth = reauth


@dataclass(frozen=True)
class MetricsResult:
    metrics: dict[str, Any]
    metadata: dict[str, Any]


METRIC_FIELDS = (
    "views", "likes", "comments", "shares", "saves", "watch_time_ms",
    "average_watch_time_ms", "audience_retention",
)


def _account(platform: str, settings: Settings) -> tuple[str, AnalyticsAccount]:
    expired_without_refresh = False
    with SessionLocal.begin() as session:
        row = session.scalar(
            select(AnalyticsAccount)
            .where(
                AnalyticsAccount.platform == platform,
                AnalyticsAccount.status == "CONNECTED",
            )
            .order_by(AnalyticsAccount.created_at)
            .limit(1)
            .with_for_update()
        )
        if row is None:
            raise AnalyticsProviderError(f"{platform}_ACCOUNT_NOT_CONFIGURED")
        if (row.token_expires_at and row.token_expires_at <= datetime.now(timezone.utc)
                and not row.refresh_token_ciphertext):
            row.status = "REAUTH_REQUIRED"
            expired_without_refresh = True
            token = ""
        else:
            token = decrypt_token(settings, row.access_token_ciphertext)
        # Return only a detached, non-secret account copy after the transaction ends.
        account = AnalyticsAccount(
            platform=row.platform,
            account_id=row.account_id,
            display_name=row.display_name,
            scopes=list(row.scopes or []),
            account_metadata=dict(row.account_metadata or {}),
            token_expires_at=row.token_expires_at,
            refresh_token_ciphertext=row.refresh_token_ciphertext,
        )
    if expired_without_refresh:
        raise AnalyticsProviderError(f"{platform}_TOKEN_EXPIRED", reauth=True)
    return token, account


def _request_json(method: str, url: str, *, timeout: float, **kwargs: Any) -> dict[str, Any]:
    try:
        response = httpx.request(method, url, timeout=httpx.Timeout(timeout, connect=8), **kwargs)
        body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise AnalyticsProviderError("ANALYTICS_PROVIDER_UNAVAILABLE", retryable=True) from exc
    error = body.get("error") if isinstance(body, dict) else None
    if response.is_error or error:
        code = str((error or {}).get("code") or f"HTTP_{response.status_code}")
        numeric_code = (error or {}).get("code")
        reasons = [str(item.get("reason", "")) for item in (error or {}).get("errors", [])]
        reauth = (
            numeric_code in {10, 190, 200, 401}
            or code in {"10", "190", "200", "401"}
            or "insufficientPermissions" in reasons
            or code in {"invalid_grant", "UNAUTHENTICATED"}
        )
        retryable = (
            response.status_code == 429 or response.status_code >= 500
            or numeric_code in {4, 17, 32, 613}
            or any(reason in {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded"} for reason in reasons)
        )
        if reauth:
            raise AnalyticsProviderError("ANALYTICS_ACCOUNT_REAUTH_REQUIRED", reauth=True)
        raise AnalyticsProviderError(
            f"ANALYTICS_PROVIDER_{code[:80]}", retryable=retryable
        )
    if not isinstance(body, dict):
        raise AnalyticsProviderError("ANALYTICS_PROVIDER_RESPONSE_INVALID")
    return body


def _meta_values(body: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in body.get("data") or []:
        name = str(item.get("name") or "")
        values = item.get("values") or []
        value: Any = values[-1].get("value") if values else None
        if value is None and isinstance(item.get("total_value"), dict):
            value = item["total_value"].get("value")
        if value is not None:
            result[name] = value
    return result


def _first_value(value: Any) -> Any:
    if isinstance(value, dict):
        if "value" in value:
            return value["value"]
        values = value.get("values")
        if isinstance(values, list) and values:
            return values[-1].get("value") if isinstance(values[-1], dict) else values[-1]
    if isinstance(value, list) and value:
        entry = value[-1]
        return entry.get("value") if isinstance(entry, dict) else entry
    return value


def _integer(value: Any) -> int | None:
    value = _first_value(value)
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        parsed = int(value)
        return parsed if parsed >= 0 else None
    return None


def _derive(metadata: dict[str, Any]) -> dict[str, Any]:
    fields = {key: None for key in METRIC_FIELDS}
    fields.update({key: value for key, value in metadata.items() if key in fields})
    views, likes, comments, shares = (
        fields["views"], fields["likes"], fields["comments"], fields["shares"]
    )
    fields["engagement_rate_internal"] = (
        (likes + comments + shares) / views * 100
        if views is not None and views > 0
        and likes is not None and comments is not None and shares is not None
        else None
    )
    return fields


def _tiktok(publication: Publication, settings: Settings) -> MetricsResult:
    if not publication.platform_post_id:
        raise AnalyticsProviderError("WAITING_FOR_PUBLICATION_ID")
    try:
        token, account_id = _get_tiktok_token(settings)
        with SessionLocal() as session:
            account = session.get(TikTokAccount, account_id)
            scopes = set(account.scopes or []) if account else set()
        if "video.list" not in scopes:
            raise AnalyticsProviderError("TIKTOK_VIDEO_LIST_SCOPE_REQUIRED", reauth=True)
        raw = TikTokClient(settings).fetch_video_metrics(token, publication.platform_post_id)
    except TikTokApiError as exc:
        code = exc.error_code[:120]
        if not code.startswith("TIKTOK_"):
            code = "TIKTOK_" + code
        reauth = "scope_not_authorized" in code or "access_token_invalid" in code
        raise AnalyticsProviderError(code, retryable=exc.retryable, reauth=reauth) from exc
    values = {
        "views": _integer(raw.get("view_count")),
        "likes": _integer(raw.get("like_count")),
        "comments": _integer(raw.get("comment_count")),
        "shares": _integer(raw.get("share_count")),
    }
    return MetricsResult(_derive(values), {
        "provider": "tiktok_display_api",
        "provider_version": "v2",
        "provider_fields": ["view_count", "like_count", "comment_count", "share_count"],
        "metric_definitions": {"views": "TikTok view_count"},
    })


def _get_tiktok_token(settings: Settings) -> tuple[str, Any]:
    from app.services.distribution import _get_account_token

    try:
        return _get_account_token(settings)
    except Exception as exc:
        raise AnalyticsProviderError("TIKTOK_ACCOUNT_REAUTH_REQUIRED", reauth=True) from exc


def _meta_request(
    platform: str, media_id: str, token: str, settings: Settings, metrics: list[str],
    account_id: str,
) -> dict[str, Any]:
    version = settings.meta_graph_api_version.strip("/")
    url = f"https://graph.facebook.com/{version}/{quote(media_id, safe='')}/insights"
    try:
        try:
            return _request_json(
                "GET", url, timeout=settings.analytics_request_timeout_seconds,
                params={"metric": ",".join(metrics), "access_token": token},
            )
        except AnalyticsProviderError as exc:
            if not exc.reauth:
                raise
            refreshed = _meta_refresh(platform, account_id, settings)
            if not refreshed:
                raise
            return _request_json(
                "GET", url, timeout=settings.analytics_request_timeout_seconds,
                params={"metric": ",".join(metrics), "access_token": refreshed},
            )
    except AnalyticsProviderError as exc:
        if exc.reauth or exc.retryable:
            raise
        raise AnalyticsProviderError(f"{platform}_INSIGHTS_UNAVAILABLE") from exc


def _meta_refresh(platform: str, account_id: str, settings: Settings) -> str | None:
    if not settings.meta_app_id or not settings.meta_app_secret:
        return None
    with SessionLocal.begin() as session:
        row = session.scalar(select(AnalyticsAccount).where(
            AnalyticsAccount.platform == platform,
            AnalyticsAccount.account_id == account_id,
        ).with_for_update())
        if row is None:
            return None
        token = decrypt_token(settings, row.access_token_ciphertext)
        url = f"https://graph.facebook.com/{settings.meta_graph_api_version}/oauth/access_token"
        try:
            response = httpx.get(
                url,
                params={
                    "grant_type": "fb_exchange_token",
                    "client_id": settings.meta_app_id,
                    "client_secret": settings.meta_app_secret.get_secret_value(),
                    "fb_exchange_token": token,
                },
                timeout=httpx.Timeout(settings.analytics_request_timeout_seconds, connect=8),
            )
            body = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AnalyticsProviderError("META_TOKEN_REFRESH_UNAVAILABLE", retryable=True) from exc
        if response.is_error or not body.get("access_token"):
            row.status = "REAUTH_REQUIRED"
            return None
        row.access_token_ciphertext = encrypt_token(settings, body["access_token"])
        row.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(body.get("expires_in", 0)))
        row.status = "CONNECTED"
        return body["access_token"]


def _instagram(publication: Publication, settings: Settings) -> MetricsResult:
    if not publication.platform_post_id:
        raise AnalyticsProviderError("WAITING_FOR_PUBLICATION_ID")
    token, account = _account("INSTAGRAM", settings)
    if account.token_expires_at and account.token_expires_at <= datetime.now(timezone.utc) + timedelta(days=14):
        refreshed = _meta_refresh("INSTAGRAM", account.account_id, settings)
        if refreshed:
            token = refreshed
        elif account.token_expires_at <= datetime.now(timezone.utc):
            raise AnalyticsProviderError("INSTAGRAM_TOKEN_EXPIRED", reauth=True)
    wanted = [
        "views", "likes", "comments", "shares", "saved",
        "ig_reels_video_view_total_time", "ig_reels_avg_watch_time",
    ]
    try:
        raw = _meta_request("INSTAGRAM", publication.platform_post_id, token, settings, wanted, account.account_id)
        provider = _meta_values(raw)
    except AnalyticsProviderError as exc:
        # Some Graph API versions/accounts reject a list containing a metric that is
        # unavailable for that media type. Retry the candidates individually.
        if exc.reauth or exc.retryable:
            raise
        provider = {}
        for metric in wanted:
            try:
                provider.update(_meta_values(_meta_request(
                    "INSTAGRAM", publication.platform_post_id, token, settings, [metric], account.account_id
                )))
            except AnalyticsProviderError as metric_error:
                if metric_error.reauth or metric_error.retryable:
                    raise
    values = {
        "views": _integer(provider.get("views")),
        "likes": _integer(provider.get("likes")),
        "comments": _integer(provider.get("comments")),
        "shares": _integer(provider.get("shares")),
        "saves": _integer(provider.get("saved")),
        "watch_time_ms": _integer(provider.get("ig_reels_video_view_total_time")),
        "average_watch_time_ms": _integer(provider.get("ig_reels_avg_watch_time")),
    }
    if not any(value is not None for value in values.values()):
        raise AnalyticsProviderError("INSTAGRAM_INSIGHTS_UNAVAILABLE")
    return MetricsResult(_derive(values), {
        "provider": "instagram_graph_api",
        "provider_version": settings.meta_graph_api_version,
        "provider_fields": list(provider),
        "metric_definitions": {"saves": "Instagram saved", "watch_time_ms": "Milliseconds"},
    })


def _facebook(publication: Publication, settings: Settings) -> MetricsResult:
    if not publication.platform_post_id:
        raise AnalyticsProviderError("WAITING_FOR_PUBLICATION_ID")
    token, account = _account("FACEBOOK", settings)
    if account.token_expires_at and account.token_expires_at <= datetime.now(timezone.utc) + timedelta(days=14):
        refreshed = _meta_refresh("FACEBOOK", account.account_id, settings)
        if refreshed:
            token = refreshed
        elif account.token_expires_at <= datetime.now(timezone.utc):
            raise AnalyticsProviderError("FACEBOOK_TOKEN_EXPIRED", reauth=True)
    wanted = [
        "fb_reels_total_plays", "post_video_likes_by_reaction_type",
        "post_video_social_actions", "post_video_view_time",
        "post_video_avg_time_watched", "post_video_retention_graph",
    ]
    raw = _meta_request("FACEBOOK", publication.platform_post_id, token, settings, wanted, account.account_id)
    provider = _meta_values(raw)
    if not provider:
        # As with Instagram, query metrics individually because eligible sets vary by Reel.
        for metric in wanted:
            try:
                provider.update(_meta_values(_meta_request(
                    "FACEBOOK", publication.platform_post_id, token, settings, [metric], account.account_id
                )))
            except AnalyticsProviderError as exc:
                if exc.reauth or exc.retryable:
                    raise
    interactions = provider.get("post_video_social_actions")
    likes_map = provider.get("post_video_likes_by_reaction_type")
    likes = sum(v for v in (likes_map.values() if isinstance(likes_map, dict) else []) if isinstance(v, (int, float)))
    social = interactions if isinstance(interactions, dict) else {}
    retention = provider.get("post_video_retention_graph")
    if retention is not None and not isinstance(retention, list):
        retention = _first_value(retention)
    values = {
        "views": _integer(provider.get("fb_reels_total_plays")),
        "likes": int(likes) if likes_map is not None else None,
        "comments": _integer(social.get("comment") or social.get("comments")),
        "shares": _integer(social.get("share") or social.get("shares")),
        "watch_time_ms": _integer(provider.get("post_video_view_time")),
        "average_watch_time_ms": _integer(provider.get("post_video_avg_time_watched")),
        "audience_retention": retention,
    }
    if not any(value is not None for value in values.values()):
        raise AnalyticsProviderError("FACEBOOK_INSIGHTS_UNAVAILABLE")
    return MetricsResult(_derive(values), {
        "provider": "facebook_graph_api",
        "provider_version": settings.meta_graph_api_version,
        "provider_fields": list(provider),
        "metric_definitions": {
            "views": "fb_reels_total_plays includes replays",
            "watch_time_ms": "Milliseconds, includes replays",
        },
    })


def _youtube_refresh(account_id: str, settings: Settings) -> str | None:
    if not settings.youtube_client_id or not settings.youtube_client_secret:
        with SessionLocal.begin() as session:
            row = session.scalar(select(AnalyticsAccount).where(
                AnalyticsAccount.platform == "YOUTUBE",
                AnalyticsAccount.account_id == account_id,
            ).with_for_update())
            if row is not None:
                row.status = "REAUTH_REQUIRED"
        return None
    with SessionLocal.begin() as session:
        row = session.scalar(
            select(AnalyticsAccount).where(
                AnalyticsAccount.platform == "YOUTUBE",
                AnalyticsAccount.account_id == account_id,
            ).with_for_update()
        )
        if row is None or not row.refresh_token_ciphertext:
            return None
        refresh = decrypt_token(settings, row.refresh_token_ciphertext)
        try:
            response = httpx.post(
                "https://oauth2.googleapis.com/token",
                data={"client_id": settings.youtube_client_id,
                      "client_secret": settings.youtube_client_secret.get_secret_value(),
                      "refresh_token": refresh, "grant_type": "refresh_token"},
                timeout=httpx.Timeout(settings.analytics_request_timeout_seconds, connect=8),
            )
            result = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AnalyticsProviderError("YOUTUBE_TOKEN_REFRESH_UNAVAILABLE", retryable=True) from exc
        if response.is_error or not result.get("access_token"):
            row.status = "REAUTH_REQUIRED"
            return None
        row.access_token_ciphertext = encrypt_token(settings, result["access_token"])
        row.token_expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(result.get("expires_in", 3600)))
        row.status = "CONNECTED"
        return result["access_token"]


def _youtube_request(
    url: str, params: dict[str, str], token: str, account: AnalyticsAccount,
    settings: Settings,
) -> tuple[dict[str, Any], str]:
    try:
        body = _request_json(
            "GET", url, timeout=settings.analytics_request_timeout_seconds,
            params=params, headers={"Authorization": f"Bearer {token}"},
        )
        return body, token
    except AnalyticsProviderError as exc:
        if not exc.reauth or not account.refresh_token_ciphertext:
            raise
        refreshed = _youtube_refresh(account.account_id, settings)
        if not refreshed:
            raise AnalyticsProviderError("YOUTUBE_ACCOUNT_REAUTH_REQUIRED", reauth=True) from exc
        body = _request_json(
            "GET", url, timeout=settings.analytics_request_timeout_seconds,
            params=params, headers={"Authorization": f"Bearer {refreshed}"},
        )
        return body, refreshed


def _youtube(publication: Publication, settings: Settings) -> MetricsResult:
    if not publication.platform_post_id:
        raise AnalyticsProviderError("WAITING_FOR_PUBLICATION_ID")
    token, account = _account("YOUTUBE", settings)
    # Refresh shortly before expiry; the token has already been decrypted by _account.
    expires = account.token_expires_at
    if expires and expires <= datetime.now(timezone.utc) + timedelta(minutes=5):
        refreshed = _youtube_refresh(account.account_id, settings)
        if not refreshed:
            raise AnalyticsProviderError("YOUTUBE_TOKEN_EXPIRED", reauth=True)
        token = refreshed
    published = publication.published_at or datetime.now(timezone.utc)
    end = datetime.now(timezone.utc).date().isoformat()
    start = published.date().isoformat()
    url = "https://youtubeanalytics.googleapis.com/v2/reports"
    params = {
        "ids": "channel==MINE", "startDate": start, "endDate": end,
        "metrics": "views,likes,comments,shares,estimatedMinutesWatched,averageViewDuration",
        "filters": f"video=={publication.platform_post_id}",
    }
    body, token = _youtube_request(url, params, token, account, settings)
    headers = [column.get("name") for column in body.get("columnHeaders", [])]
    rows = body.get("rows") or []
    if not rows:
        raise AnalyticsProviderError("YOUTUBE_REPORT_NOT_READY", retryable=True)
    row = dict(zip(headers, rows[0])) if rows else {}
    metrics = {
        "views": _integer(row.get("views")),
        "likes": _integer(row.get("likes")),
        "comments": _integer(row.get("comments")),
        "shares": _integer(row.get("shares")),
        "watch_time_ms": int(float(row["estimatedMinutesWatched"]) * 60_000)
        if row.get("estimatedMinutesWatched") is not None else None,
        "average_watch_time_ms": int(float(row["averageViewDuration"]) * 1_000)
        if row.get("averageViewDuration") is not None else None,
    }
    retention = None
    try:
        retention_body, token = _youtube_request(
            url,
            {
                "ids": "channel==MINE", "startDate": start, "endDate": end,
                "metrics": "audienceWatchRatio", "dimensions": "elapsedVideoTimeRatio",
                "filters": f"video=={publication.platform_post_id}",
            },
            token, account, settings,
        )
        retention_headers = [c.get("name") for c in retention_body.get("columnHeaders", [])]
        retention = [dict(zip(retention_headers, values)) for values in retention_body.get("rows", [])]
    except AnalyticsProviderError as exc:
        if exc.reauth or exc.retryable:
            raise
    metrics["audience_retention"] = retention or None
    return MetricsResult(_derive(metrics), {
        "provider": "youtube_analytics_api",
        "provider_version": "v2",
        "provider_fields": list(row),
        "period": {"start_date": start, "end_date": end},
        "metric_definitions": {"watch_time_ms": "estimatedMinutesWatched converted to milliseconds"},
    })


def fetch_metrics(publication: Publication, settings: Settings) -> MetricsResult:
    platform = publication.platform.upper()
    if platform in {"TIKTOK", "TIKTOK_REELS"}:
        return _tiktok(publication, settings)
    if platform in {"INSTAGRAM", "INSTAGRAM_REELS"}:
        return _instagram(publication, settings)
    if platform in {"YOUTUBE", "YOUTUBE_SHORTS"}:
        return _youtube(publication, settings)
    if platform in {"FACEBOOK", "FACEBOOK_REELS"}:
        return _facebook(publication, settings)
    raise AnalyticsProviderError("ANALYTICS_PLATFORM_UNSUPPORTED")


def configured_platforms(settings: Settings) -> set[str]:
    platforms: set[str] = set()
    with SessionLocal() as session:
        rows = session.scalars(select(AnalyticsAccount).where(AnalyticsAccount.status == "CONNECTED"))
        platforms.update(row.platform for row in rows)
        tiktok = session.scalar(select(TikTokAccount).where(TikTokAccount.status == "CONNECTED").limit(1))
        if tiktok is not None and "video.list" in (tiktok.scopes or []):
            platforms.add("TIKTOK")
    return platforms
