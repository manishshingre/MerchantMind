"""Record measured inventory waste.

Revision ID: 0010
Revises: 0009
"""

from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recorded_waste",
        sa.Column("merchant_id", sa.String(64), primary_key=True),
        sa.Column("item_id", sa.String(64), primary_key=True),
        sa.Column("observed_at", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("quantity", sa.Integer, nullable=False),
        sa.ForeignKeyConstraint(["merchant_id", "item_id"], ["catalogue_items.merchant_id", "catalogue_items.id"]),
        sa.CheckConstraint("quantity >= 0", name="nonnegative_recorded_waste"),
    )


def downgrade() -> None:
    op.drop_table("recorded_waste")
