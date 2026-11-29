"""Record seasonal markdown deadlines separately from sell-by dates.

Revision ID: 0008
Revises: 0007
"""

from alembic import op
import sqlalchemy as sa


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("stock_observations", sa.Column("markdown_ends_at", sa.DateTime(timezone=True)))
    op.alter_column("stock_observations", "sell_by_at", existing_type=sa.DateTime(timezone=True), nullable=True)
    op.create_check_constraint(
        "one_stock_deadline", "stock_observations", "(sell_by_at IS NULL) <> (markdown_ends_at IS NULL)",
    )
    op.create_check_constraint("valid_markdown_end", "stock_observations", "observed_at < markdown_ends_at")


def downgrade() -> None:
    # PostgreSQL refuses to enforce NOT NULL while seasonal observations are present.
    op.alter_column("stock_observations", "sell_by_at", existing_type=sa.DateTime(timezone=True), nullable=False)
    op.drop_constraint("valid_markdown_end", "stock_observations", type_="check")
    op.drop_constraint("one_stock_deadline", "stock_observations", type_="check")
    op.drop_column("stock_observations", "markdown_ends_at")
