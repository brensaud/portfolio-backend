"""Strict upload metadata and byte-free resume version responses."""

from __future__ import annotations

import unicodedata
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_PDF_BYTES = 5 * 1024 * 1024
MAX_RESUME_VERSIONS = 20
PUBLIC_RESUME_PDF = "/api/v1/resume/pdf"


class ResumeUploadMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=100)
    filename: str = Field(min_length=5, max_length=180)

    @field_validator("label", "filename")
    @classmethod
    def printable(cls, value: str) -> str:
        if any(unicodedata.category(c).startswith("C") for c in value):
            raise ValueError("Use printable characters only")
        return value

    @field_validator("filename")
    @classmethod
    def safe_pdf_filename(cls, value: str) -> str:
        if any(c in value for c in ("/", "\\", ":", "..")) or not value.lower().endswith(".pdf"):
            raise ValueError("Use a PDF filename without paths")
        return value


class ResumeVersionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    original_filename: str
    size_bytes: int
    mime_type: str
    uploaded_at: datetime
    uploaded_by: str
    is_active: bool = False


class ResumeVersionList(BaseModel):
    items: list[ResumeVersionOut]
    active_version_id: uuid.UUID | None
    max_versions: int = MAX_RESUME_VERSIONS
    max_upload_bytes: int = MAX_PDF_BYTES
