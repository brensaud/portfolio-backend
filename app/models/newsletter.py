"""
NewsletterSubscriber ORM model.

Status flow:
  pending  → email submitted, awaiting confirmation click
  active   → confirmed via token link (or immediately if double-opt-in skipped)
  unsubscribed → opted out

`token` is a random UUID used in confirmation and unsubscribe links.
Emails are never exposed in links — only the opaque token is.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NewsletterSubscriber(Base):
    __tablename__ = "newsletter_subscribers"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    email: Mapped[str] = mapped_column(String(254), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )
    # Opaque token for confirmation + unsubscribe links; never returned publicly
    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    # Where the subscription was initiated (e.g. "footer", "article-end")
    source: Mapped[str | None] = mapped_column(String(100), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    unsubscribed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_newsletter_subscribers_email",  "email",  unique=True),
        Index("ix_newsletter_subscribers_token",  "token",  unique=True),
        Index("ix_newsletter_subscribers_status", "status"),
        Index("ix_newsletter_subscribers_created_at", "created_at"),
    )

    def __repr__(self) -> str:
        return f"<NewsletterSubscriber email={self.email!r} status={self.status!r}>"
