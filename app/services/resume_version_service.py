"""Resume version lifecycle with serialized mutations and atomic audit/storage."""

from __future__ import annotations

import logging
import uuid
from typing import Literal

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.resume import ResumeVersion
from app.repositories.audit_repo import AuditRepository
from app.repositories.resume_repo import ResumeRepository
from app.repositories.resume_version_repo import ResumeVersionRepository
from app.schemas.admin.resume_versions import (
    MAX_RESUME_VERSIONS,
    ResumeUploadMetadata,
    ResumeVersionList,
    ResumeVersionOut,
)

logger = logging.getLogger(__name__)

ResumeAction = Literal["activate", "deactivate", "delete"]


class ResumeVersionService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._versions = ResumeVersionRepository(session)
        self._profiles = ResumeRepository(session)
        self._audit = AuditRepository(session)

    async def list_versions(self) -> ResumeVersionList:
        rows = await self._versions.list_versions()
        items = [
            ResumeVersionOut.model_validate(row).model_copy(update={"is_active": active})
            for row, active in rows
        ]
        return ResumeVersionList(
            items=items, active_version_id=next((row.id for row in items if row.is_active), None)
        )

    async def detail(self, version_id: uuid.UUID) -> ResumeVersionOut:
        # The bounded list keeps active status and metadata in a consistent statement.
        for item in (await self.list_versions()).items:
            if item.id == version_id:
                return item
        raise HTTPException(404, "Resume version not found")

    async def upload(
        self, metadata: ResumeUploadMetadata, content: bytes, *, actor: str, ip_address: str | None
    ) -> ResumeVersionOut:
        try:
            await self._profiles.get_profile(for_update=True)
            count = await self._session.scalar(select(func.count()).select_from(ResumeVersion))
            if count is not None and count >= MAX_RESUME_VERSIONS:
                raise HTTPException(
                    409, "Keep at most 20 versions; delete an inactive version first"
                )
            row = ResumeVersion(
                label=metadata.label,
                original_filename=metadata.filename,
                content=content,
                size_bytes=len(content),
                mime_type="application/pdf",
                uploaded_by=actor,
            )
            self._session.add(row)
            await self._session.flush()
            await self._audit.write(
                action="admin.resume.version.uploaded",
                actor=actor,
                resource_type="resume_version",
                resource_id=str(row.id),
                metadata={"size_bytes": row.size_bytes},
                ip_address=ip_address,
            )
            result = ResumeVersionOut.model_validate(row)
            await self._session.commit()
            return result
        except Exception as error:
            await self._session.rollback()
            if isinstance(error, SQLAlchemyError):
                # PostgreSQL diagnostics can include row values even with hide_parameters.
                logger.error("Resume storage mutation failed (%s)", type(error).__name__)
                raise HTTPException(503, "Resume storage unavailable. Please try again.") from None
            raise

    async def mutate(
        self, version_id: uuid.UUID, action: ResumeAction, *, actor: str, ip_address: str | None
    ) -> None:
        try:
            profile = await self._profiles.get_profile(for_update=True)
            row = await self._versions.get(version_id)
            if row is None:
                raise HTTPException(404, "Resume version not found")
            previous = profile.active_version_id
            if action == "activate":
                if previous == version_id:
                    await self._session.commit()
                    return  # Idempotent retry; no duplicate audit entry.
                profile.active_version_id = version_id
                profile.pdf_managed = True
            elif action == "deactivate":
                if previous != version_id:
                    raise HTTPException(409, "This version is no longer active; refresh the list")
                profile.active_version_id = None
                profile.pdf_managed = True
            else:
                if previous == version_id:
                    raise HTTPException(
                        409, "Deactivate or replace the active version before deleting"
                    )
                await self._session.delete(row)
            event = {"activate": "activated", "deactivate": "deactivated", "delete": "deleted"}[
                action
            ]
            await self._audit.write(
                action=f"admin.resume.version.{event}",
                actor=actor,
                resource_type="resume_version",
                resource_id=str(version_id),
                metadata={"previous_active_id": str(previous) if previous else None},
                ip_address=ip_address,
            )
            await self._session.commit()
        except Exception as error:
            await self._session.rollback()
            if isinstance(error, SQLAlchemyError):
                # PostgreSQL diagnostics can include row values even with hide_parameters.
                logger.error("Resume storage mutation failed (%s)", type(error).__name__)
                raise HTTPException(503, "Resume storage unavailable. Please try again.") from None
            raise

    async def download(self, version_id: uuid.UUID | None = None) -> tuple[uuid.UUID, bytes]:
        result = await self._versions.download(version_id)
        if result is None:
            raise HTTPException(
                404, "Resume PDF not available", headers={"Cache-Control": "no-store"}
            )
        return result
