"""Allow orders without reliable customer identifiers.

Revision ID: 0011
Revises: 0010
"""

from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("transactions", "customer_id", existing_type=sa.String(64), nullable=True)


def downgrade() -> None:
    # Preserve anonymous orders instead of fabricating customer identities.
    op.alter_column("transactions", "customer_id", existing_type=sa.String(64), nullable=False)
