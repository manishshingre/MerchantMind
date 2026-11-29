"""Store contextual offer outcomes.

Revision ID: 0009
Revises: 0008
"""

from alembic import op
import sqlalchemy as sa

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "offer_posteriors",
        sa.Column("merchant_id", sa.String(64), sa.ForeignKey("merchants.id"), primary_key=True),
        sa.Column("category_id", sa.String(64), primary_key=True),
        sa.Column("objective", sa.String(32), primary_key=True),
        sa.Column("arm", sa.String(64), primary_key=True),
        sa.Column("wins", sa.Integer, nullable=False),
        sa.Column("losses", sa.Integer, nullable=False),
        sa.CheckConstraint("wins >= 0 AND losses >= 0", name="nonnegative_offer_outcomes"),
    )


def downgrade() -> None:
    op.drop_table("offer_posteriors")
