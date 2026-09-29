"""NewsletterSubscriber data-access layer."""

from __future__ import annotations

import uuid
from datetime import UTC

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.newsletter import NewsletterSubscriber


class NewsletterRepository:
    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    # ── reads ─────────────────────────────────────────────────────────────────

    async def get_by_email(self, email: str) -> NewsletterSubscriber | None:
        r = await self._db.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.email == email)
        )
        return r.scalar_one_or_none()

    async def get_by_token(self, token: str) -> NewsletterSubscriber | None:
        r = await self._db.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.token == token)
        )
        return r.scalar_one_or_none()

    async def get_by_id(self, id: uuid.UUID) -> NewsletterSubscriber | None:
        r = await self._db.execute(
            select(NewsletterSubscriber).where(NewsletterSubscriber.id == id)
        )
        return r.scalar_one_or_none()

    async def list_admin(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        search: str | None = None,
        status: str | None = None,
    ) -> tuple[list[NewsletterSubscriber], int]:
        q = select(NewsletterSubscriber)
        if search:
            q = q.where(NewsletterSubscriber.email.ilike(f"%{search}%"))
        if status:
            q = q.where(NewsletterSubscriber.status == status)
        total_q = select(func.count()).select_from(q.subquery())
        total = (await self._db.execute(total_q)).scalar_one()
        rows = (
            (
                await self._db.execute(
                    q.order_by(NewsletterSubscriber.created_at.desc())
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            )
            .scalars()
            .all()
        )
        return list(rows), total

    async def list_active_for_export(self) -> list[NewsletterSubscriber]:
        r = await self._db.execute(
            select(NewsletterSubscriber)
            .where(NewsletterSubscriber.status == "active")
            .order_by(NewsletterSubscriber.created_at.asc())
        )
        return list(r.scalars().all())

    # ── writes ────────────────────────────────────────────────────────────────

    async def create(
        self,
        *,
        email: str,
        token: str,
        source: str | None,
    ) -> NewsletterSubscriber:
        sub = NewsletterSubscriber(
            id=uuid.uuid4(),
            email=email,
            token=token,
            source=source,
            status="pending",
        )
        self._db.add(sub)
        await self._db.flush()
        return sub

    async def confirm(self, sub: NewsletterSubscriber) -> NewsletterSubscriber:
        from datetime import datetime

        sub.status = "active"
        sub.confirmed_at = datetime.now(tz=UTC)
        await self._db.flush()
        return sub

    async def unsubscribe(self, sub: NewsletterSubscriber) -> NewsletterSubscriber:
        from datetime import datetime

        sub.status = "unsubscribed"
        sub.unsubscribed_at = datetime.now(tz=UTC)
        await self._db.flush()
        return sub

    async def delete(self, sub: NewsletterSubscriber) -> None:
        await self._db.delete(sub)
        await self._db.flush()
