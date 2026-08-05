"""Business logic for the newsletter subscription system."""

from __future__ import annotations

import math
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.repositories.newsletter_repo import NewsletterRepository
from app.schemas.admin.newsletter import AdminSubscriberOut, AdminSubscribersPage
from app.schemas.newsletter import SubscribeResponse
from app.services.email_service import AbstractEmailService


class NewsletterService:
    def __init__(self, db: AsyncSession, email: AbstractEmailService) -> None:
        self._db = db
        self._repo = NewsletterRepository(db)
        self._email = email

    # ── public ────────────────────────────────────────────────────────────────

    async def subscribe(
        self, email: str, source: str | None
    ) -> SubscribeResponse:
        existing = await self._repo.get_by_email(email)
        if existing:
            if existing.status == "active":
                # Don't reveal whether this email is already subscribed
                return SubscribeResponse(
                    message="Check your inbox to confirm your subscription."
                )
            if existing.status == "unsubscribed":
                # Re-subscribe: issue a new token and move back to pending
                existing.token = str(uuid.uuid4())
                existing.status = "pending"
                existing.unsubscribed_at = None
                await self._db.flush()
                sub = existing
            else:
                # Already pending — resend confirmation
                sub = existing
        else:
            sub = await self._repo.create(
                email=email,
                token=str(uuid.uuid4()),
                source=source,
            )

        await self._db.commit()
        await self._db.refresh(sub)

        confirm_url = (
            f"{settings.site_url}/newsletter/confirm/{sub.token}"
        )
        await self._email.send_newsletter_confirmation(
            to_email=sub.email,
            confirm_url=confirm_url,
        )
        return SubscribeResponse(
            message="Check your inbox to confirm your subscription."
        )

    async def confirm(self, token: str) -> bool:
        """Return True on success, False if token is invalid."""
        sub = await self._repo.get_by_token(token)
        if sub is None or sub.status not in ("pending",):
            return False
        await self._repo.confirm(sub)
        await self._db.commit()
        return True

    async def unsubscribe(self, token: str) -> bool:
        """Return True on success, False if token is invalid."""
        sub = await self._repo.get_by_token(token)
        if sub is None or sub.status == "unsubscribed":
            return False
        await self._repo.unsubscribe(sub)
        await self._db.commit()
        return True

    # ── admin reads ───────────────────────────────────────────────────────────

    async def list_subscribers(
        self,
        *,
        page: int = 1,
        page_size: int = 50,
        search: str | None = None,
        status: str | None = None,
    ) -> AdminSubscribersPage:
        rows, total = await self._repo.list_admin(
            page=page,
            page_size=page_size,
            search=search,
            status=status,
        )
        return AdminSubscribersPage(
            items=[AdminSubscriberOut.model_validate(r) for r in rows],
            total=total,
            page=page,
            page_size=page_size,
            pages=math.ceil(total / page_size) if total else 0,
        )

    async def export_csv(self) -> str:
        """Return active subscribers as a CSV string for download."""
        rows = await self._repo.list_active_for_export()
        lines = ["email,source,confirmed_at,created_at"]
        for r in rows:
            confirmed = r.confirmed_at.isoformat() if r.confirmed_at else ""
            lines.append(
                f"{r.email},{r.source or ''},{confirmed},{r.created_at.isoformat()}"
            )
        return "\n".join(lines)

    # ── admin mutations ───────────────────────────────────────────────────────

    async def delete_subscriber(self, id: uuid.UUID) -> None:
        sub = await self._repo.get_by_id(id)
        if sub is None:
            raise LookupError(f"Subscriber {id} not found")
        await self._repo.delete(sub)
        await self._db.commit()
