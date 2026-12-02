"""Store bounded PDF versions and a single active resume pointer.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resume_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("label", sa.String(100), nullable=False),
        sa.Column("original_filename", sa.String(180), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("mime_type", sa.String(50), nullable=False),
        sa.Column("uploaded_by", sa.String(254), nullable=False),
        sa.Column(
            "uploaded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.CheckConstraint(
            "size_bytes > 0 AND size_bytes <= 5242880", name="ck_resume_version_size"
        ),
        sa.CheckConstraint("mime_type = 'application/pdf'", name="ck_resume_version_mime"),
    )
    with op.batch_alter_table("resume_profile") as batch:
        batch.add_column(
            sa.Column("pdf_managed", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch.add_column(sa.Column("active_version_id", sa.Uuid(as_uuid=True), nullable=True))
        batch.create_foreign_key(
            "fk_resume_active_version",
            "resume_versions",
            ["active_version_id"],
            ["id"],
            ondelete="RESTRICT",
        )


def downgrade() -> None:
    with op.batch_alter_table("resume_profile") as batch:
        batch.drop_constraint("fk_resume_active_version", type_="foreignkey")
        batch.drop_column("active_version_id")
        batch.drop_column("pdf_managed")
    op.drop_table("resume_versions")
