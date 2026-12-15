"""Photo metadata: a summary of findings, and the full metadata encrypted.

Revision ID: 0007_photo_metadata
Revises: 0006_photo_readings
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007_photo_metadata"
down_revision = "0006_photo_readings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("attachments", sa.Column("meta_summary", JSONB))
    op.add_column("attachments", sa.Column("meta_encrypted", sa.LargeBinary))


def downgrade() -> None:
    op.drop_column("attachments", "meta_encrypted")
    op.drop_column("attachments", "meta_summary")
