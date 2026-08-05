"""Public newsletter schemas."""

from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class SubscribeRequest(BaseModel):
    email: EmailStr
    source: str | None = Field(default=None, max_length=100)

    model_config = {"extra": "forbid"}


class UnsubscribeRequest(BaseModel):
    token: str = Field(min_length=1, max_length=64)

    model_config = {"extra": "forbid"}


class SubscribeResponse(BaseModel):
    message: str
