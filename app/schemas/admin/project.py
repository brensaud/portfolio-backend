"""
Admin-facing Pydantic schemas for project management.

AdminProjectSummary  — compact shape for the admin list.
AdminProjectDetail   — full shape for editor and mutation responses.
ProjectCreate        — POST /admin/api/projects body.
ProjectUpdate        — PUT /admin/api/projects/{id} body (all fields optional).
ProjectReorderItem   — single item in a reorder request.
ProjectReorderRequest — PATCH /admin/api/projects/reorder body.
AdminProjectsPage    — pagination envelope.

Design:
  • extra="forbid" on all input schemas.
  • from_attributes=True on output schemas.
  • thumbnail_url validated as http/https on input.
  • links.href validated as http/https on input.
  • slug is server-generated; never in input schemas.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    HttpUrl,
    TypeAdapter,
    field_validator,
    model_validator,
)


def _http_url(value: str) -> str:
    value = value.strip()
    url = TypeAdapter(HttpUrl).validate_python(value)
    if url.username is not None or url.password is not None or any(c.isspace() for c in value):
        raise ValueError("Use an HTTP(S) URL without credentials or whitespace.")
    return value


class ProjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @field_validator("title", "description", "category", mode="before", check_fields=False)
    @classmethod
    def required_text(cls, value: str | None) -> str:
        if value is None or not isinstance(value, str) or not value.strip():
            raise ValueError("This field must contain text.")
        return value.strip()

    @field_validator(
        "tech_stack", "links", "is_featured", "display_order", mode="before", check_fields=False
    )
    @classmethod
    def cannot_clear_required_field(cls, value: Any) -> Any:
        if value is None:
            raise ValueError("This field cannot be null; omit it to keep its value.")
        return value


# ── Shared link shape ─────────────────────────────────────────────────────────


class ProjectLinkInput(BaseModel):
    """Validated link for create/update requests."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=100)
    href: str = Field(min_length=1, max_length=500)
    type: Literal["github", "demo", "case-study", "article"]

    @field_validator("href")
    @classmethod
    def href_must_be_http(cls, v: str) -> str:
        return _http_url(v)


# ── Output schemas ────────────────────────────────────────────────────────────


class AdminProjectSummary(BaseModel):
    """Compact shape for the admin project list."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    slug: str
    title: str
    subtitle: str | None
    category: str
    status: str
    is_featured: bool
    display_order: int
    thumbnail_url: str | None
    created_at: datetime
    updated_at: datetime


class AdminProjectDetail(BaseModel):
    """Full shape for the project editor and all mutation responses."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    id: uuid.UUID
    slug: str
    title: str
    subtitle: str | None
    description: str
    category: str
    status: str
    tech_stack: list[str]
    is_featured: bool
    display_order: int
    links: list[Any]
    thumbnail_url: str | None
    created_at: datetime
    updated_at: datetime


class AdminProjectsPage(BaseModel):
    items: list[AdminProjectSummary]
    total: int = Field(ge=0)
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int = Field(ge=0)


# ── Input schemas ─────────────────────────────────────────────────────────────


class ProjectCreate(ProjectInput):
    """Request body for POST /admin/api/projects."""

    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    subtitle: str | None = Field(default=None, max_length=500)
    description: str = Field(min_length=1, max_length=5000)
    category: str = Field(min_length=1, max_length=50)
    tech_stack: list[str] = Field(default_factory=list, max_length=20)
    is_featured: bool = Field(default=False)
    display_order: int = Field(default=0, ge=0, le=9999)
    links: list[ProjectLinkInput] = Field(default_factory=list, max_length=10)
    thumbnail_url: str | None = Field(default=None, max_length=500)

    @field_validator("tech_stack")
    @classmethod
    def tech_stack_item_length(cls, v: list[str]) -> list[str]:
        for item in v:
            if not item.strip() or len(item.strip()) > 50:
                raise ValueError("Each tech_stack item must contain 1–50 characters.")
        return [item.strip() for item in v]

    @field_validator("thumbnail_url")
    @classmethod
    def thumbnail_must_be_http(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _http_url(v)


class ProjectUpdate(ProjectInput):
    """Request body for PUT /admin/api/projects/{id}. All fields optional."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=300)
    subtitle: str | None = Field(default=None, max_length=500)
    description: str | None = Field(default=None, min_length=1, max_length=5000)
    category: str | None = Field(default=None, min_length=1, max_length=50)
    tech_stack: list[str] | None = Field(default=None, max_length=20)
    is_featured: bool | None = Field(default=None)
    display_order: int | None = Field(default=None, ge=0, le=9999)
    links: list[ProjectLinkInput] | None = Field(default=None, max_length=10)
    thumbnail_url: str | None = Field(default=None, max_length=500)
    # Explicit sentinel: set to True to clear thumbnail_url to null
    clear_thumbnail: bool = Field(default=False)

    @field_validator("tech_stack")
    @classmethod
    def tech_stack_item_length(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        for item in v:
            if not item.strip() or len(item.strip()) > 50:
                raise ValueError("Each tech_stack item must contain 1–50 characters.")
        return [item.strip() for item in v]

    @field_validator("thumbnail_url")
    @classmethod
    def thumbnail_must_be_http(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _http_url(v)

    @model_validator(mode="after")
    def thumbnail_intent(self) -> ProjectUpdate:
        if self.clear_thumbnail and self.thumbnail_url is not None:
            raise ValueError("Cannot set and clear thumbnail_url in the same request.")
        return self


class ProjectReorderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    display_order: int = Field(ge=0, le=9999)


class ProjectReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ProjectReorderItem] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def distinct_ids(self) -> ProjectReorderRequest:
        if len({item.id for item in self.items}) != len(self.items):
            raise ValueError("Each project may appear only once in a reorder request.")
        return self
