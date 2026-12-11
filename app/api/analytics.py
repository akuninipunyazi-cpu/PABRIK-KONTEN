from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.webhooks import _authorize
from app.analytics.service import dashboard_data, detail_rows, list_accounts, upsert_account
from app.db.session import get_db
from app.schemas.analytics import (
    AnalyticsAccountList,
    AnalyticsAccountResponse,
    AnalyticsAccountUpsert,
    AnalyticsAccountWriteResponse,
)

router = APIRouter()


def _auth(request: Request, x_webhook_secret: str | None) -> None:
    _authorize(request, x_webhook_secret)


@router.post(
    "/webhooks/analytics/accounts",
    response_model=AnalyticsAccountWriteResponse,
    status_code=status.HTTP_200_OK,
)
def connect_analytics_account(
    payload: AnalyticsAccountUpsert,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> AnalyticsAccountWriteResponse:
    _auth(request, x_webhook_secret)
    settings = request.app.state.settings
    if not settings.tiktok_token_encryption_key:
        raise HTTPException(status_code=503, detail="Analytics token encryption is not configured")
    try:
        row = upsert_account(
            session,
            platform=payload.platform,
            account_id=payload.account_id,
            display_name=payload.display_name,
            access_token=payload.access_token.get_secret_value(),
            refresh_token=payload.refresh_token.get_secret_value() if payload.refresh_token else None,
            token_expires_at=payload.token_expires_at,
            scopes=payload.scopes,
            metadata={},
            settings=settings,
        )
        session.commit()
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception:
        session.rollback()
        raise HTTPException(status_code=503, detail="Could not save analytics account") from None
    return AnalyticsAccountWriteResponse(
        platform=row.platform, account_id=row.account_id,
        status=row.status, credentials_stored=True,
    )


@router.get("/webhooks/analytics/accounts", response_model=AnalyticsAccountList)
def get_analytics_accounts(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> AnalyticsAccountList:
    _auth(request, x_webhook_secret)
    return AnalyticsAccountList(accounts=[AnalyticsAccountResponse(**row) for row in list_accounts(session)])


@router.get("/webhooks/analytics/dashboard")
def get_analytics_dashboard(
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    _auth(request, x_webhook_secret)
    return dashboard_data(session)


@router.get("/webhooks/analytics/details")
def get_analytics_details(
    request: Request,
    limit: int = Query(default=1000, ge=1, le=5000),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> dict[str, Any]:
    _auth(request, x_webhook_secret)
    return {"items": detail_rows(session, limit=limit)}
