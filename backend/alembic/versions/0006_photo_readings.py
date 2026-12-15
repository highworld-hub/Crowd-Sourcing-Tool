"""Claude's readings of report photos.

Revision ID: 0006_photo_readings
Revises: 0005_story_leads
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0006_photo_readings"
down_revision = "0005_story_leads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "photo_readings",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "attachment_id",
            UUID(as_uuid=True),
            sa.ForeignKey("attachments.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("model", sa.String(60), nullable=False),
        sa.Column("result", JSONB, nullable=False),
        sa.Column("created_by", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_photo_readings_attachment_id", "photo_readings", ["attachment_id"])


def downgrade() -> None:
    op.drop_table("photo_readings")
