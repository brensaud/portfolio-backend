"""PDF bytes share the same transaction as metadata and the active pointer."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.resume import ResumeProfile, ResumeVersion


class ResumeVersionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_versions(self) -> list[tuple[ResumeVersion, bool]]:
        result = await self._session.execute(
            select(ResumeVersion, ResumeProfile.active_version_id == ResumeVersion.id)
            .outerjoin(ResumeProfile, ResumeProfile.id == 1)
            .order_by(ResumeVersion.uploaded_at.desc(), ResumeVersion.id.desc())
        )
        return [(version, bool(active)) for version, active in result]

    async def get(self, version_id: uuid.UUID) -> ResumeVersion | None:
        return await self._session.get(ResumeVersion, version_id)

    async def download(self, version_id: uuid.UUID | None = None) -> tuple[uuid.UUID, bytes] | None:
        # Explicitly fetch bytes only for downloads. Public selection is one statement,
        # so a concurrent activation never exposes an arbitrary inactive version.
        stmt = select(ResumeVersion.id, ResumeVersion.content)
        if version_id is None:
            stmt = stmt.join(ResumeProfile, ResumeProfile.active_version_id == ResumeVersion.id)
            stmt = stmt.where(ResumeProfile.id == 1, ResumeProfile.pdf_managed.is_(True))
        else:
            stmt = stmt.where(ResumeVersion.id == version_id)
        row = (await self._session.execute(stmt)).one_or_none()
        return (row[0], row[1]) if row else None
