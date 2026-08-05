"""
Public newsletter endpoints.

  POST /api/v1/newsletter/subscribe      — subscribe (double opt-in)
  GET  /api/v1/newsletter/confirm/{token} — confirm subscription from email link
  POST /api/v1/newsletter/unsubscribe    — unsubscribe via token
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.schemas.newsletter import SubscribeRequest, SubscribeResponse, UnsubscribeRequest
from app.services.email_service import AbstractEmailService, get_email_service
from app.services.newsletter_service import NewsletterService

router = APIRouter()


def _get_service(
    db: AsyncSession = Depends(get_db),
    email: AbstractEmailService = Depends(get_email_service),
) -> NewsletterService:
    return NewsletterService(db, email)


@router.post(
    "/newsletter/subscribe",
    response_model=SubscribeResponse,
    summary="Subscribe to the newsletter",
)
async def subscribe(
    payload: SubscribeRequest,
    service: NewsletterService = Depends(_get_service),
) -> SubscribeResponse:
    return await service.subscribe(payload.email, payload.source)


@router.get(
    "/newsletter/confirm/{token}",
    response_model=SubscribeResponse,
    summary="Confirm newsletter subscription",
)
async def confirm(
    token: str,
    service: NewsletterService = Depends(_get_service),
) -> SubscribeResponse:
    ok = await service.confirm(token)
    if not ok:
        raise HTTPException(status_code=400, detail="Invalid or expired confirmation link.")
    return SubscribeResponse(message="Subscription confirmed. Welcome!")


@router.post(
    "/newsletter/unsubscribe",
    response_model=SubscribeResponse,
    summary="Unsubscribe from the newsletter",
)
async def unsubscribe(
    payload: UnsubscribeRequest,
    service: NewsletterService = Depends(_get_service),
) -> SubscribeResponse:
    ok = await service.unsubscribe(payload.token)
    if not ok:
        raise HTTPException(status_code=400, detail="Invalid unsubscribe token.")
    return SubscribeResponse(message="You have been unsubscribed.")
