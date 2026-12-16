"""Claim reports: the link to the post or video where the reporter saw the claim.

Revision ID: 0011_report_links
Revises: 0010_videos
Create Date: 2026-12-16
"""

import sqlalchemy as sa
from alembic import op

revision = "0011_report_links"
down_revision = "0010_videos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("link", sa.String(500)))
    op.add_column("reports", sa.Column("link_canonical", sa.String(500)))
    op.add_column("reports", sa.Column("link_platform", sa.String(20)))
    op.create_index("ix_reports_link_canonical", "reports", ["link_canonical"])


def downgrade() -> None:
    op.drop_index("ix_reports_link_canonical", "reports")
    op.drop_column("reports", "link_platform")
    op.drop_column("reports", "link_canonical")
    op.drop_column("reports", "link")
