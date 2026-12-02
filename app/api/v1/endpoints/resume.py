"""
Public resume endpoint.

  GET /api/v1/resume — returns the full structured resume.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.resume_download import pdf_response
from app.db.session import get_db
from app.schemas.resume import ResumePublic
from app.services.resume_service import ResumeService
from app.services.resume_version_service import ResumeVersionService

router = APIRouter()


def _get_service(db: AsyncSession = Depends(get_db)) -> ResumeService:
    return ResumeService(db)


@router.get(
    "/resume",
    response_model=ResumePublic,
    summary="Get public resume",
)
async def get_resume(
    response: Response,
    service: ResumeService = Depends(_get_service),
) -> ResumePublic:
    response.headers["Cache-Control"] = "no-store"
    return await service.get_public()


@router.get("/resume/pdf", summary="Download the currently active resume")
async def download_resume(db: AsyncSession = Depends(get_db)) -> Response:
    return pdf_response(*(await ResumeVersionService(db).download()))
