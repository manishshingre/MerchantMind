"""Versioned import commits and channel-specific consent.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("import_commits",
        sa.Column("merchant_id", sa.String(64), sa.ForeignKey("merchants.id"), primary_key=True),
        sa.Column("fingerprint", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False), sa.Column("version", sa.String(8), nullable=False),
        sa.Column("actor", sa.String(64), nullable=False), sa.Column("source_keys", JSONB, nullable=False),
        sa.Column("counts", JSONB, nullable=False), sa.Column("committed_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("consent_channels",
        sa.Column("merchant_id", sa.String(64), primary_key=True), sa.Column("customer_id", sa.String(64), primary_key=True),
        sa.Column("channel", sa.String(16), primary_key=True), sa.Column("consent", sa.Boolean, nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False), sa.Column("evidence_reference", sa.String(256), nullable=False),
        sa.ForeignKeyConstraint(["merchant_id", "customer_id"], ["customers.merchant_id", "customers.id"]))


def downgrade():
    op.drop_table("consent_channels")
    op.drop_table("import_commits")
