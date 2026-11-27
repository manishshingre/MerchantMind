"""Cache cited research by taxonomy, category and objective."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "research_cache",
        sa.Column("taxonomy_version", sa.String(16), nullable=False),
        sa.Column("category_id", sa.String(64), nullable=False),
        sa.Column("objective", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(64), nullable=False),
        sa.Column("retrieved_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("strategies", JSONB(), nullable=False),
        sa.ForeignKeyConstraint(
            ["taxonomy_version", "category_id"],
            ["taxonomy_categories.taxonomy_version", "taxonomy_categories.id"],
        ),
        sa.PrimaryKeyConstraint("taxonomy_version", "category_id", "objective"),
    )


def downgrade() -> None:
    op.drop_table("research_cache")
