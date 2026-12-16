"""Videos from the scene, and keyframes as attachments.

Revision ID: 0010_videos
Revises: 0009_sign_in
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0010_videos"
down_revision = "0009_sign_in"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "videos",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "report_id", UUID(as_uuid=True), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("status", sa.String(20), nullable=False, server_default="awaiting_upload"),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("declared", JSONB, nullable=False, server_default="{}"),
        sa.Column("freshness", JSONB),
        sa.Column("location_check", JSONB),
        sa.Column("location_encrypted", sa.LargeBinary),
        sa.Column("upload_token_hash", sa.String(64)),
        sa.Column("upload_expires_at", sa.DateTime(timezone=True)),
        sa.Column("storage_key", sa.String(200), unique=True),
        sa.Column("mime", sa.String(40)),
        sa.Column("size_bytes", sa.Integer),
        sa.Column("duration_ms", sa.Integer),
        sa.Column("width", sa.Integer),
        sa.Column("height", sa.Integer),
        sa.Column("sha256", sa.String(64)),
        sa.Column("meta_summary", JSONB),
        sa.Column("meta_encrypted", sa.LargeBinary),
        sa.Column("error", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("received_at", sa.DateTime(timezone=True)),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "status in ('awaiting_upload','processing','ready','failed')", name="ck_videos_status"
        ),
        sa.CheckConstraint("source in ('recorded','camera_app','upload')", name="ck_videos_source"),
    )
    op.create_index("ix_videos_report_id", "videos", ["report_id"])
    op.create_index("ix_videos_status", "videos", ["status"])
    op.add_column(
        "attachments",
        sa.Column("video_id", UUID(as_uuid=True), sa.ForeignKey("videos.id", ondelete="CASCADE")),
    )
    op.add_column("attachments", sa.Column("frame_ms", sa.Integer))
    op.create_index("ix_attachments_video_id", "attachments", ["video_id"])


def downgrade() -> None:
    op.drop_index("ix_attachments_video_id", "attachments")
    op.drop_column("attachments", "frame_ms")
    op.drop_column("attachments", "video_id")
    op.drop_table("videos")
