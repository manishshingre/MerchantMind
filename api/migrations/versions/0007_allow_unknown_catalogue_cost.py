"""Allow unknown current catalogue costs

Revision ID: 0007
Revises: 0006
"""

from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("catalogue_items", "cost_paise", existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    # PostgreSQL refuses the downgrade while an unknown cost remains in the catalogue.
    op.alter_column("catalogue_items", "cost_paise", existing_type=sa.Integer(), nullable=False)
