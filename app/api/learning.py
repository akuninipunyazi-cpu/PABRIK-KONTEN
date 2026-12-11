from __future__ import annotations

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.webhooks import _authorize
from app.config.settings import Settings
from app.db.session import get_db
from app.learning.service import (
    RecommendationDecisionConflict,
    RecommendationNotFound,
    get_learning_run,
    list_learning_insights,
    list_learning_recommendations,
    queue_learning_run,
    submit_recommendation_decision,
)
from app.schemas.learning import (
    LearningRecommendationDecision,
    LearningRecommendationDecisionResponse,
    LearningRecommendationList,
    LearningRecommendationResponse,
    LearningRunRequest,
    LearningRunResponse,
)
from app.services.intake import SourceRowConflict

router = APIRouter()


def _auth(request: Request, secret: str | None) -> None:
    _authorize(request, secret)


@router.post(
    "/webhooks/learning/runs",
    response_model=LearningRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def start_learning_run(
    payload: LearningRunRequest,
    request: Request,
    response: Response,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key", max_length=160),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> LearningRunResponse:
    _auth(request, x_webhook_secret)
    settings: Settings = request.app.state.settings
    if settings.learning_mode != "live":
        raise HTTPException(status_code=503, detail="Learning Engine is disabled")
    try:
        run, idempotent = queue_learning_run(
            session,
            settings=settings,
            idempotency_key=payload.idempotency_key or idempotency_key,
            period_start=payload.period_start,
            period_end=payload.period_end,
            requested_by="api",
        )
        session.commit()
    except Exception:
        session.rollback()
        raise HTTPException(status_code=503, detail="Could not queue learning run") from None
    if idempotent:
        response.status_code = status.HTTP_200_OK
    return LearningRunResponse.model_validate(run)


@router.get("/webhooks/learning/runs/{run_id}", response_model=LearningRunResponse)
def read_learning_run(
    run_id: UUID,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> LearningRunResponse:
    _auth(request, x_webhook_secret)
    run = get_learning_run(session, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Learning run was not found")
    return LearningRunResponse.model_validate(run)


@router.get(
    "/webhooks/learning/recommendations",
    response_model=LearningRecommendationList,
)
def read_learning_recommendations(
    request: Request,
    decision: Literal["PENDING_REVIEW", "ACCEPTED", "REJECTED", "ALL"] = Query(
        default="PENDING_REVIEW"
    ),
    limit: int = Query(default=200, ge=1, le=500),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> LearningRecommendationList:
    _auth(request, x_webhook_secret)
    rows = list_learning_recommendations(
        session,
        decision=None if decision == "ALL" else decision,
        limit=limit,
    )
    return LearningRecommendationList(
        recommendations=[LearningRecommendationResponse.model_validate(row) for row in rows]
    )


@router.get("/webhooks/learning/insights")
def read_learning_insights(
    request: Request,
    run_id: UUID | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=2000),
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> dict:
    _auth(request, x_webhook_secret)
    rows = list_learning_insights(session, run_id=run_id, limit=limit)
    return {
        "insights": [
            {
                "id": row.id,
                "run_id": row.run_id,
                "created_at": row.created_at,
                "analysis_period": row.analysis_period,
                "platform": row.platform,
                "category": row.category,
                "insight_type": row.insight_type,
                "insight": row.insight,
                "confidence": row.confidence,
                "recommendation": row.recommendation,
                "evidence_json": row.evidence_json,
                "source_publication_ids": row.source_publication_ids,
            }
            for row in rows
        ]
    }


@router.post(
    "/webhooks/learning/recommendations/{recommendation_id}/decision",
    response_model=LearningRecommendationDecisionResponse,
)
def decide_learning_recommendation(
    recommendation_id: UUID,
    payload: LearningRecommendationDecision,
    request: Request,
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    session: Session = Depends(get_db),
) -> LearningRecommendationDecisionResponse:
    _auth(request, x_webhook_secret)
    allowed_reviewers = {
        email.strip().casefold()
        for email in request.app.state.settings.learning_reviewer_emails.split(",")
        if email.strip()
    }
    if not allowed_reviewers:
        raise HTTPException(status_code=503, detail="Learning reviewer allowlist is not configured")
    if payload.reviewer.strip().casefold() not in allowed_reviewers:
        raise HTTPException(status_code=403, detail="Reviewer is not authorized")
    try:
        result = submit_recommendation_decision(
            session,
            recommendation_id=recommendation_id,
            payload=payload,
            settings=request.app.state.settings,
        )
    except RecommendationNotFound as exc:
        raise HTTPException(status_code=404, detail="Learning recommendation was not found") from exc
    except RecommendationDecisionConflict as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="This recommendation already has a different terminal decision",
        ) from exc
    except IntegrityError as exc:
        session.rollback()
        raise HTTPException(
            status_code=503,
            detail="Could not create the accepted idea; retry with the same recommendation",
        ) from exc
    except SourceRowConflict as exc:
        session.rollback()
        raise HTTPException(
            status_code=409,
            detail="This recommendation intake key already exists with different idea data",
        ) from exc
    except ValueError as exc:
        session.rollback()
        raise HTTPException(status_code=422, detail="The accepted idea is invalid") from exc
    return LearningRecommendationDecisionResponse(**result)
