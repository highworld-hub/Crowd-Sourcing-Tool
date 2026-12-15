"""Outbreak alerts and the reports in them.

Revision ID: 0004_alerts
Revises: 0003_fact_checks
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0004_alerts"
down_revision = "0003_fact_checks"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("ref", sa.String(20), nullable=False, unique=True),
        sa.Column("county_code", sa.Integer, sa.ForeignKey("counties.code"), nullable=False),
        sa.Column("group", sa.String(12), nullable=False),
        sa.Column("severity", sa.String(8), nullable=False, server_default="low"),
        sa.Column("status", sa.String(8), nullable=False, server_default="active"),
        sa.Column("first_report_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_report_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("county_informed_at", sa.DateTime(timezone=True)),
        sa.Column("county_informed_by", sa.String(80)),
        sa.Column("county_informed_note", sa.Text),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("closed_by", sa.String(80)),
        sa.Column("close_note", sa.Text),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status in ('active','closed')", name="ck_alerts_status"),
        sa.CheckConstraint("severity in ('low','medium','high')", name="ck_alerts_severity"),
    )
    op.create_index("ix_alerts_ref", "alerts", ["ref"])
    op.create_index("ix_alerts_county_code", "alerts", ["county_code"])
    op.create_index("ix_alerts_severity", "alerts", ["severity"])
    op.create_index("ix_alerts_status", "alerts", ["status"])
    op.create_index("ix_alerts_last_report_at", "alerts", ["last_report_at"])
    op.create_index("ix_alerts_created_at", "alerts", ["created_at"])

    op.create_table(
        "alert_reports",
        sa.Column(
            "alert_id", UUID(as_uuid=True), sa.ForeignKey("alerts.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "report_id",
            UUID(as_uuid=True),
            sa.ForeignKey("reports.id", ondelete="CASCADE"),
            primary_key=True,
            unique=True,
        ),
        sa.Column("added_by", sa.String(80), nullable=False),
        sa.Column("added_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("alert_reports")
    op.drop_table("alerts")
