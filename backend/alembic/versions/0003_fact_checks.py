"""Fact-checks and their links to reports.

Revision ID: 0003_fact_checks
Revises: 0002_assignment
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0003_fact_checks"
down_revision = "0002_assignment"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "fact_checks",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("ref", sa.String(20), nullable=False, unique=True),
        sa.Column("claim", sa.Text, nullable=False),
        sa.Column("topic", sa.String(20), nullable=False),
        sa.Column("harm", sa.String(10), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("verdict", sa.String(12)),
        sa.Column("headline_en", sa.String(300)),
        sa.Column("headline_sw", sa.String(300)),
        sa.Column("explanation_en", sa.Text),
        sa.Column("explanation_sw", sa.Text),
        sa.Column("sources", JSONB, nullable=False, server_default="[]"),
        sa.Column("expert_name", sa.String(200)),
        sa.Column("expert_note", sa.Text),
        sa.Column("approvals", JSONB, nullable=False, server_default="[]"),
        sa.Column("corrections", JSONB, nullable=False, server_default="[]"),
        sa.Column("created_by", sa.String(80), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status in ('draft','in_review','approved')", name="ck_fact_checks_status"),
    )
    op.create_index("ix_fact_checks_ref", "fact_checks", ["ref"], unique=True)
    op.create_index("ix_fact_checks_topic", "fact_checks", ["topic"])
    op.create_index("ix_fact_checks_status", "fact_checks", ["status"])
    op.create_index("ix_fact_checks_verdict", "fact_checks", ["verdict"])
    op.create_index("ix_fact_checks_created_at", "fact_checks", ["created_at"])

    op.create_table(
        "fact_check_reports",
        sa.Column(
            "fact_check_id", UUID(as_uuid=True), sa.ForeignKey("fact_checks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "report_id", UUID(as_uuid=True), sa.ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("linked_by", sa.String(80), nullable=False),
        sa.Column("linked_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_fact_check_reports_report_id", "fact_check_reports", ["report_id"])


def downgrade() -> None:
    op.drop_table("fact_check_reports")
    op.drop_table("fact_checks")
