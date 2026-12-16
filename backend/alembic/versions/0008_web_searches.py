"""Reverse image search results for report photos.

Revision ID: 0008_web_searches
Revises: 0007_photo_metadata
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0008_web_searches"
down_revision = "0007_photo_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "web_searches",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attachment_id",
            UUID(as_uuid=True),
            sa.ForeignKey("attachments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("provider", sa.String(60), nullable=False),
        sa.Column("result", JSONB, nullable=False),
        sa.Column("created_by", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_web_searches_attachment_id", "web_searches", ["attachment_id"])


def downgrade() -> None:
    op.drop_table("web_searches")
