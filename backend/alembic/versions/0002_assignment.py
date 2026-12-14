"""Desk assignment: who on the desk is handling a report.

Revision ID: 0002_assignment
Revises: 0001_initial
Create Date: 2026-12-14
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_assignment"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reports", sa.Column("assigned_to", sa.String(80), nullable=True))
    op.create_index("ix_reports_assigned_to", "reports", ["assigned_to"])


def downgrade() -> None:
    op.drop_index("ix_reports_assigned_to", table_name="reports")
    op.drop_column("reports", "assigned_to")
