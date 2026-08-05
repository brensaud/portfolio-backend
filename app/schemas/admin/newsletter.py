"""Admin newsletter schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel


class AdminSubscriberOut(BaseModel):
    id: uuid.UUID
    email: str
    status: str
    source: str | None
    confirmed_at: datetime | None
    unsubscribed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminSubscribersPage(BaseModel):
    items: list[AdminSubscriberOut]
    total: int
    page: int
    page_size: int
    pages: int
