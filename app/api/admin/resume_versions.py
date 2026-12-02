"""Authenticated raw PDF uploads avoid multipart temporary files and filename paths."""

from __future__ import annotations

import uuid
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.resume_download import pdf_response
from app.core.admin_deps import get_current_admin
from app.core.config import settings
from app.db.session import get_db
from app.schemas.admin.resume_versions import (
    MAX_PDF_BYTES,
    ResumeUploadMetadata,
    ResumeVersionList,
    ResumeVersionOut,
)
from app.services.resume_pdf import validate_resume_pdf
from app.services.resume_version_service import ResumeVersionService

router = APIRouter()


def _service(db: AsyncSession = Depends(get_db)) -> ResumeVersionService:
    return ResumeVersionService(db)


def _check_origin(request: Request) -> None:
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.allowed_origins:
        raise HTTPException(403, "Origin not allowed")


@router.get("", response_model=ResumeVersionList)
async def list_versions(service: ResumeVersionService = Depends(_service)) -> ResumeVersionList:
    return await service.list_versions()


@router.post("", response_model=ResumeVersionOut, status_code=201)
async def upload(
    request: Request,
    service: ResumeVersionService = Depends(_service),
    actor: str = Depends(get_current_admin),
) -> ResumeVersionOut:
    _check_origin(request)
    if request.headers.get("content-type", "").lower() != "application/pdf":
        raise HTTPException(415, "Content-Type must be application/pdf")
    encoded = request.headers.get("x-resume-metadata", "")
    try:
        if not encoded or len(encoded) > 4096:
            raise ValueError("Metadata length")
        metadata = ResumeUploadMetadata.model_validate_json(unquote(encoded, errors="strict"))
    except (ValidationError, ValueError, UnicodeError):
        raise HTTPException(422, "Provide a label and a safe .pdf filename") from None
    try:
        length = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(422, "Invalid upload length") from None
    if length < 0:
        raise HTTPException(422, "Invalid upload length")
    if length > MAX_PDF_BYTES:
        raise HTTPException(413, "PDF must be no larger than 5 MiB")
    content = bytearray()
    async for chunk in request.stream():
        if len(content) + len(chunk) > MAX_PDF_BYTES:
            raise HTTPException(413, "PDF must be no larger than 5 MiB")
        content.extend(chunk)
    data = bytes(content)
    await run_in_threadpool(validate_resume_pdf, data)
    return await service.upload(
        metadata, data, actor=actor, ip_address=request.client.host if request.client else None
    )


@router.get("/{version_id}", response_model=ResumeVersionOut)
async def detail(
    version_id: uuid.UUID,
    service: ResumeVersionService = Depends(_service),
) -> ResumeVersionOut:
    return await service.detail(version_id)


@router.get("/{version_id}/download")
async def download(
    version_id: uuid.UUID,
    service: ResumeVersionService = Depends(_service),
) -> Response:
    return pdf_response(*(await service.download(version_id)))


@router.patch("/{version_id}/activate", status_code=204)
async def activate(
    version_id: uuid.UUID,
    request: Request,
    service: ResumeVersionService = Depends(_service),
    actor: str = Depends(get_current_admin),
) -> None:
    _check_origin(request)
    await service.mutate(
        version_id,
        "activate",
        actor=actor,
        ip_address=request.client.host if request.client else None,
    )


@router.patch("/{version_id}/deactivate", status_code=204)
async def deactivate(
    version_id: uuid.UUID,
    request: Request,
    service: ResumeVersionService = Depends(_service),
    actor: str = Depends(get_current_admin),
) -> None:
    _check_origin(request)
    await service.mutate(
        version_id,
        "deactivate",
        actor=actor,
        ip_address=request.client.host if request.client else None,
    )


@router.delete("/{version_id}", status_code=204)
async def delete(
    version_id: uuid.UUID,
    request: Request,
    service: ResumeVersionService = Depends(_service),
    actor: str = Depends(get_current_admin),
) -> None:
    _check_origin(request)
    await service.mutate(
        version_id,
        "delete",
        actor=actor,
        ip_address=request.client.host if request.client else None,
    )
