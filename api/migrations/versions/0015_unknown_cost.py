"""Allow transaction lines with unknown cost.

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.alter_column("transaction_items", "unit_cost_paise", existing_type=sa.Integer(), nullable=True)


def downgrade():
    op.alter_column("transaction_items", "unit_cost_paise", existing_type=sa.Integer(), nullable=False)
