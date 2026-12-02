"""
Resume ORM models.

Six tables covering resume content and managed PDFs:

  ResumeProfile       — singleton row: headline + summary paragraphs + PDF URL
  ResumeVersion       — bounded PDF bytes and version metadata
  ResumeExperience    — experience/employment entries (ordered by sort_order)
  ResumeSkillGroup    — named groups of skills (Backend, AI Engineering, etc.)
  ResumeEducation     — education entries
  ResumeCertification — certifications and learning items
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    Uuid,
    false,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.types import StringArray


class ResumeProfile(Base):
    """Singleton row — always exactly one row (id = 1)."""

    __tablename__ = "resume_profile"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    headline: Mapped[str] = mapped_column(String(300), nullable=False)
    # Migration 0007 uses JSON on PostgreSQL. Retain legacy SQLite serialization.
    # Ordered list of summary paragraphs
    summary_paragraphs: Mapped[list[str]] = mapped_column(
        StringArray().with_variant(JSON(), "postgresql"),
        nullable=False,
        default=list,
        server_default="[]",
    )
    pdf_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pdf_managed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    active_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("resume_versions.id", name="fk_resume_active_version", ondelete="RESTRICT"),
        nullable=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ResumeVersion(Base):
    __tablename__ = "resume_versions"
    __table_args__ = (
        CheckConstraint("size_bytes > 0 AND size_bytes <= 5242880", name="ck_resume_version_size"),
        CheckConstraint("mime_type = 'application/pdf'", name="ck_resume_version_mime"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    label: Mapped[str] = mapped_column(String(100), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(180), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    mime_type: Mapped[str] = mapped_column(String(50), nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(254), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    # Never load PDF contents for a metadata query, even accidentally through lazy access.
    content: Mapped[bytes] = mapped_column(
        LargeBinary, nullable=False, deferred=True, deferred_raiseload=True
    )


class ResumeExperience(Base):
    __tablename__ = "resume_experience"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    role: Mapped[str] = mapped_column(String(200), nullable=False)
    context: Mapped[str] = mapped_column(String(200), nullable=False)
    # period is a free-form string ("2024 – present") — flexible enough for all cases
    period: Mapped[str] = mapped_column(String(100), nullable=False)
    highlights: Mapped[list[str]] = mapped_column(
        StringArray().with_variant(JSON(), "postgresql"),
        nullable=False,
        default=list,
        server_default="[]",
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ResumeSkillGroup(Base):
    __tablename__ = "resume_skill_groups"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    group_name: Mapped[str] = mapped_column(String(100), nullable=False)
    skills: Mapped[list[str]] = mapped_column(
        StringArray().with_variant(JSON(), "postgresql"),
        nullable=False,
        default=list,
        server_default="[]",
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ResumeEducation(Base):
    __tablename__ = "resume_education"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    institution: Mapped[str] = mapped_column(String(200), nullable=False)
    degree: Mapped[str] = mapped_column(String(200), nullable=False)
    # status: Completed / In progress / Planned / Self-directed
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class ResumeCertification(Base):
    __tablename__ = "resume_certifications"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str] = mapped_column(String(200), nullable=False)
    # status: Completed / In progress / Planned / Self-directed
    status: Mapped[str] = mapped_column(String(50), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
