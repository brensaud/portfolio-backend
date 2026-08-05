"""
Admin newsletter endpoints.

  GET    /admin/api/newsletter/subscribers         — paginated subscriber list
  GET    /admin/api/newsletter/subscribers/export  — download active subscribers CSV
  DELETE /admin/api/newsletter/subscribers/{id}    — GDPR hard delete
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.admin_deps import get_current_admin
from app.db.session import get_db
from app.schemas.admin.newsletter import AdminSubscribersPage
from app.services.email_service import AbstractEmailService, get_email_service
from app.services.newsletter_service import NewsletterService

router = APIRouter()
_protected = APIRouter(dependencies=[Depends(get_current_admin)])


def _get_service(
    db: AsyncSession = Depends(get_db),
    email: AbstractEmailService = Depends(get_email_service),
) -> NewsletterService:
    return NewsletterService(db, email)


@_protected.get(
    "/subscribers",
    response_model=AdminSubscribersPage,
    summary="List newsletter subscribers",
)
async def list_subscribers(
    page:      int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    search:    str | None = Query(default=None),
    status:    str | None = Query(default=None),
    service: NewsletterService = Depends(_get_service),
) -> AdminSubscribersPage:
    return await service.list_subscribers(
        page=page, page_size=page_size, search=search, status=status
    )


@_protected.get(
    "/subscribers/export",
    summary="Export active subscribers as CSV",
)
async def export_subscribers(
    service: NewsletterService = Depends(_get_service),
) -> Response:
    csv_content = await service.export_csv()
    return Response(
        content=csv_content,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="subscribers.csv"'},
    )


@_protected.delete(
    "/subscribers/{id}",
    status_code=204,
    summary="Delete a subscriber (GDPR)",
)
async def delete_subscriber(
    id: uuid.UUID,
    service: NewsletterService = Depends(_get_service),
) -> None:
    try:
        await service.delete_subscriber(id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


router.include_router(_protected)
