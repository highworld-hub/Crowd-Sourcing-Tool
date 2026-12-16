"""AI-generated image checks, transcripts, and voice notes.

Revision ID: 0012_ai_checks_transcripts
Revises: 0011_report_links
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0012_ai_checks_transcripts"
down_revision = "0011_report_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_checks",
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
    op.create_index("ix_ai_checks_attachment_id", "ai_checks", ["attachment_id"])
    op.add_column("videos", sa.Column("kind", sa.String(8), nullable=False, server_default="video"))
    op.create_check_constraint("ck_videos_kind", "videos", "kind in ('video','audio')")
    op.add_column("videos", sa.Column("transcript_status", sa.String(10)))
    op.add_column("videos", sa.Column("transcript", JSONB))


def downgrade() -> None:
    op.drop_column("videos", "transcript")
    op.drop_column("videos", "transcript_status")
    op.drop_constraint("ck_videos_kind", "videos")
    op.drop_column("videos", "kind")
    op.drop_table("ai_checks")
