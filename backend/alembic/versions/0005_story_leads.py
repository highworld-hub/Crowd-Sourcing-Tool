"""Story leads and their source material.

Revision ID: 0005_story_leads
Revises: 0004_alerts
Create Date: 2026-12-15
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0005_story_leads"
down_revision = "0004_alerts"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "story_leads",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("ref", sa.String(20), nullable=False, unique=True),
        sa.Column("status", sa.String(8), nullable=False, server_default="draft"),
        sa.Column("verification", sa.String(20), nullable=False, server_default="unverified"),
        sa.Column("county_code", sa.Integer, sa.ForeignKey("counties.code")),
        sa.Column("topic", sa.String(20)),
        sa.Column("title", sa.String(300)),
        sa.Column("summary", sa.Text),
        sa.Column("known", sa.Text),
        sa.Column("unknown", sa.Text),
        sa.Column("reporter_followup", sa.Text),
        sa.Column("angles", sa.Text),
        sa.Column("advice", sa.Text),
        sa.Column("sources", JSONB, nullable=False, server_default="[]"),
        sa.Column("photo_id", UUID(as_uuid=True), sa.ForeignKey("attachments.id", ondelete="SET NULL")),
        sa.Column("photo_note", sa.Text),
        sa.Column("alert_id", UUID(as_uuid=True), sa.ForeignKey("alerts.id", ondelete="SET NULL")),
        sa.Column("created_by", sa.String(80), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.Column("sent_by", sa.String(80)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status in ('draft','sent')", name="ck_story_leads_status"),
    )
    op.create_index("ix_story_leads_ref", "story_leads", ["ref"])
    op.create_index("ix_story_leads_status", "story_leads", ["status"])
    op.create_index("ix_story_leads_county_code", "story_leads", ["county_code"])
    op.create_index("ix_story_leads_created_at", "story_leads", ["created_at"])

    op.create_table(
        "story_lead_reports",
        sa.Column(
            "lead_id",
            UUID(as_uuid=True),
            sa.ForeignKey("story_leads.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "report_id", UUID(as_uuid=True), sa.ForeignKey("reports.id", ondelete="CASCADE"), primary_key=True
        ),
    )
    op.create_index("ix_story_lead_reports_report_id", "story_lead_reports", ["report_id"])
    op.create_table(
        "story_lead_fact_checks",
        sa.Column(
            "lead_id",
            UUID(as_uuid=True),
            sa.ForeignKey("story_leads.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "fact_check_id",
            UUID(as_uuid=True),
            sa.ForeignKey("fact_checks.id", ondelete="CASCADE"),
            primary_key=True,
        ),
    )
    op.create_index("ix_story_lead_fact_checks_fact_check_id", "story_lead_fact_checks", ["fact_check_id"])


def downgrade() -> None:
    op.drop_table("story_lead_fact_checks")
    op.drop_table("story_lead_reports")
    op.drop_table("story_leads")
