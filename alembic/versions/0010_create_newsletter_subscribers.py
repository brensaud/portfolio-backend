"""Create newsletter_subscribers table

Revision ID: 0010
Revises: 0009
Create Date: 2026-08-05 00:00:00.000000 UTC

One table:
  newsletter_subscribers — email, status (pending/active/unsubscribed),
    opaque token for confirmation/unsubscribe links

No seed data.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "newsletter_subscribers",
        sa.Column("id",               sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("email",            sa.String(254), nullable=False),
        sa.Column("status",           sa.String(20),  nullable=False, server_default="pending"),
        sa.Column("token",            sa.String(64),  nullable=False),
        sa.Column("source",           sa.String(100), nullable=True),
        sa.Column("confirmed_at",     sa.DateTime(timezone=True), nullable=True),
        sa.Column("unsubscribed_at",  sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at",       sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_newsletter_subscribers_email",      "newsletter_subscribers", ["email"],      unique=True)
    op.create_index("ix_newsletter_subscribers_token",      "newsletter_subscribers", ["token"],      unique=True)
    op.create_index("ix_newsletter_subscribers_status",     "newsletter_subscribers", ["status"])
    op.create_index("ix_newsletter_subscribers_created_at", "newsletter_subscribers", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_newsletter_subscribers_created_at", table_name="newsletter_subscribers")
    op.drop_index("ix_newsletter_subscribers_status",     table_name="newsletter_subscribers")
    op.drop_index("ix_newsletter_subscribers_token",      table_name="newsletter_subscribers")
    op.drop_index("ix_newsletter_subscribers_email",      table_name="newsletter_subscribers")
    op.drop_table("newsletter_subscribers")
