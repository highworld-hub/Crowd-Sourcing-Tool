"""Initial schema: counties, reports, attachments, desk notes, audit events.

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op
from geoalchemy2 import Geometry
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.reference import COUNTIES

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS postgis")

    counties = op.create_table(
        "counties",
        sa.Column("code", sa.Integer(), primary_key=True, autoincrement=False),
        sa.Column("name", sa.String(40), nullable=False, unique=True),
        sa.Column("geom", Geometry("MULTIPOLYGON", srid=4326, spatial_index=False), nullable=True),
    )
    op.create_index("ix_counties_geom", "counties", ["geom"], postgresql_using="gist")
    op.bulk_insert(counties, [{"code": code, "name": name} for code, name in COUNTIES.items()])

    op.create_table(
        "reports",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("ref", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("source", sa.String(20), nullable=False, server_default="web"),
        sa.Column("lang", sa.String(2), nullable=False, server_default="en"),
        sa.Column("county_code", sa.Integer(), sa.ForeignKey("counties.code"), nullable=False),
        sa.Column("place", sa.String(200)),
        sa.Column("category", sa.String(20)),
        sa.Column("started", sa.String(10)),
        sa.Column("affected", sa.Integer()),
        sa.Column("channel", sa.String(20)),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("contact_encrypted", sa.LargeBinary()),
        sa.Column("status", sa.String(20), nullable=False, server_default="new"),
        sa.Column("embedded_on", sa.String(120)),
        sa.Column("sender_hash", sa.String(64)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind in ('incident','claim')", name="ck_reports_kind"),
        sa.CheckConstraint("lang in ('en','sw')", name="ck_reports_lang"),
    )
    op.create_index("ix_reports_ref", "reports", ["ref"], unique=True)
    op.create_index("ix_reports_kind", "reports", ["kind"])
    op.create_index("ix_reports_county_code", "reports", ["county_code"])
    op.create_index("ix_reports_status", "reports", ["status"])
    op.create_index("ix_reports_created_at", "reports", ["created_at"])

    op.create_table(
        "attachments",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "report_id", UUID(as_uuid=True), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("storage_key", sa.String(200), nullable=False, unique=True),
        sa.Column("original_name", sa.String(120)),
        sa.Column("mime", sa.String(40), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False),
        sa.Column("dhash", sa.String(16), nullable=False),
        sa.Column("file_date", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_attachments_report_id", "attachments", ["report_id"])
    op.create_index("ix_attachments_sha256", "attachments", ["sha256"])
    op.create_index("ix_attachments_dhash", "attachments", ["dhash"])

    op.create_table(
        "desk_notes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "report_id", UUID(as_uuid=True), sa.ForeignKey("reports.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("author", sa.String(80), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_desk_notes_report_id", "desk_notes", ["report_id"])

    op.create_table(
        "audit_events",
        sa.Column("id", sa.BigInteger(), sa.Identity(), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("actor", sa.String(80), nullable=False),
        sa.Column("action", sa.String(60), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=False),
        sa.Column("details", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_audit_events_at", "audit_events", ["at"])
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index("ix_audit_events_entity_id", "audit_events", ["entity_id"])

    # The audit log is append-only: the database itself refuses updates and deletes.
    op.execute(
        """
        CREATE FUNCTION audit_events_append_only() RETURNS trigger AS $$
        BEGIN
          RAISE EXCEPTION 'audit_events is append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER audit_events_no_change
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION audit_events_append_only();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_events_no_change ON audit_events")
    op.execute("DROP FUNCTION IF EXISTS audit_events_append_only()")
    op.drop_table("audit_events")
    op.drop_table("desk_notes")
    op.drop_table("attachments")
    op.drop_table("reports")
    op.drop_table("counties")
