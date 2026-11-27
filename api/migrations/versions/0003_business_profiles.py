"""Add versioned business profiles, guardrails, and taxonomy

Revision ID: 0003
Revises: 0002
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '0003'
down_revision: str | Sequence[str] | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    taxonomy = op.create_table(
        'taxonomy_categories',
        sa.Column('taxonomy_version', sa.String(length=16), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('parent_id', sa.String(length=64), nullable=True),
        sa.Column('selectable', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['taxonomy_version', 'parent_id'], ['taxonomy_categories.taxonomy_version', 'taxonomy_categories.id']),
        sa.PrimaryKeyConstraint('taxonomy_version', 'id')
    )
    op.create_table(
        'profile_versions',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('version', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('description', sa.String(length=2000), nullable=False),
        sa.Column('objective', sa.String(length=32), nullable=False),
        sa.Column('operating_hours', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('catalogue', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('taxonomy_version', sa.String(length=16), nullable=True),
        sa.Column('category_id', sa.String(length=64), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.CheckConstraint('version > 0', name='positive_profile_version'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.ForeignKeyConstraint(['taxonomy_version', 'category_id'], ['taxonomy_categories.taxonomy_version', 'taxonomy_categories.id'], match='FULL'),
        sa.PrimaryKeyConstraint('merchant_id', 'version')
    )
    op.create_table(
        'guardrail_versions',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('version', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('max_discount_bps', sa.Integer(), nullable=False),
        sa.Column('min_margin_bps', sa.Integer(), nullable=False),
        sa.Column('budget_paise', sa.Integer(), nullable=False),
        sa.Column('redemption_cap', sa.Integer(), nullable=False),
        sa.CheckConstraint('budget_paise >= 0 AND redemption_cap >= 0', name='nonnegative_offer_caps'),
        sa.CheckConstraint('max_discount_bps BETWEEN 0 AND 10000', name='valid_discount_cap'),
        sa.CheckConstraint('min_margin_bps BETWEEN 0 AND 10000', name='valid_margin_floor'),
        sa.ForeignKeyConstraint(['merchant_id', 'version'], ['profile_versions.merchant_id', 'profile_versions.version']),
        sa.PrimaryKeyConstraint('merchant_id', 'version')
    )

    op.bulk_insert(taxonomy, [
        dict(taxonomy_version="1", id="food-and-beverage", name="Food and beverage", parent_id=None, selectable=False),
        dict(taxonomy_version="1", id="personal-care", name="Personal care", parent_id=None, selectable=False),
        dict(taxonomy_version="1", id="bakery", name="Bakery", parent_id="food-and-beverage", selectable=True),
        dict(taxonomy_version="1", id="barbershop", name="Barbershop", parent_id="personal-care", selectable=True),
        dict(taxonomy_version="1", id="salon", name="Beauty salon", parent_id="personal-care", selectable=True),
        dict(taxonomy_version="1", id="other", name="Other business", parent_id=None, selectable=True),
    ])


def downgrade() -> None:
    op.drop_table('guardrail_versions')
    op.drop_table('profile_versions')
    op.drop_table('taxonomy_categories')
