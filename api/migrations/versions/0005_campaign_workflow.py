"""Persist recommendations, experiments, and learning

Revision ID: 0005
Revises: 0004
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = '0005'
down_revision: str | Sequence[str] | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'audit_events',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('entity_id', sa.String(length=64), nullable=False),
        sa.Column('event', sa.String(length=32), nullable=False),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id')
    )
    op.create_index('ix_audit_entity', 'audit_events', ['merchant_id', 'entity_id', 'occurred_at'], unique=False)
    op.create_table(
        'learning',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('category_id', sa.String(length=64), nullable=False),
        sa.Column('strategy', sa.String(length=32), nullable=False),
        sa.Column('preference', sa.Integer(), nullable=False),
        sa.Column('observations', sa.Integer(), nullable=False),
        sa.Column('retired', sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'category_id', 'strategy')
    )
    op.create_table(
        'opportunities',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('objective', sa.String(length=32), nullable=False),
        sa.Column('blocked', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id')
    )
    op.create_table(
        'recommendations',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('version', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('opportunity_id', sa.String(length=64), nullable=False),
        sa.Column('rank', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('candidate', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('forecast', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id', 'opportunity_id'], ['opportunities.merchant_id', 'opportunities.id']),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id', 'version')
    )
    op.create_table(
        'decisions',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('idempotency_key', sa.String(length=64), nullable=False),
        sa.Column('recommendation_id', sa.String(length=64), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=16), nullable=False),
        sa.Column('request', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('response', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id', 'recommendation_id', 'version'], ['recommendations.merchant_id', 'recommendations.id', 'recommendations.version']),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'idempotency_key')
    )
    op.create_table(
        'campaigns',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('approval_key', sa.String(length=64), nullable=False),
        sa.Column('starts_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('ends_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('budget_paise', sa.Integer(), nullable=False),
        sa.Column('minimum_per_arm', sa.Integer(), nullable=False),
        sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('scenario', sa.String(length=16), nullable=False),
        sa.Column('integrity_issue', sa.String(length=240), nullable=True),
        sa.CheckConstraint('budget_paise >= 0', name='nonnegative_campaign_budget'),
        sa.CheckConstraint('starts_at < ends_at', name='positive_campaign_window'),
        sa.ForeignKeyConstraint(['merchant_id', 'approval_key'], ['decisions.merchant_id', 'decisions.idempotency_key']),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id')
    )
    op.create_table(
        'assignments',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('campaign_id', sa.String(length=64), nullable=False),
        sa.Column('customer_id', sa.String(length=64), nullable=False),
        sa.Column('arm', sa.String(length=16), nullable=False),
        sa.CheckConstraint("arm IN ('treatment', 'holdout')", name='valid_experiment_arm'),
        sa.ForeignKeyConstraint(['merchant_id', 'campaign_id'], ['campaigns.merchant_id', 'campaigns.id']),
        sa.ForeignKeyConstraint(['merchant_id', 'customer_id'], ['customers.merchant_id', 'customers.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'campaign_id', 'customer_id')
    )
    op.create_table(
        'campaign_results',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('campaign_id', sa.String(length=64), nullable=False),
        sa.Column('measured_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('result', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id', 'campaign_id'], ['campaigns.merchant_id', 'campaigns.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'campaign_id')
    )
    op.create_table(
        'delivery_events',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('campaign_id', sa.String(length=64), nullable=False),
        sa.Column('customer_id', sa.String(length=64), nullable=False),
        sa.Column('approval_key', sa.String(length=64), nullable=False),
        sa.Column('delivered_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id', 'approval_key'], ['decisions.merchant_id', 'decisions.idempotency_key']),
        sa.ForeignKeyConstraint(['merchant_id', 'campaign_id', 'customer_id'], ['assignments.merchant_id', 'assignments.campaign_id', 'assignments.customer_id']),
        sa.PrimaryKeyConstraint('merchant_id', 'campaign_id', 'customer_id')
    )
    op.create_index('ix_delivery_customer_time', 'delivery_events', ['merchant_id', 'customer_id', 'delivered_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_delivery_customer_time', table_name='delivery_events')
    op.drop_table('delivery_events')
    op.drop_table('campaign_results')
    op.drop_table('assignments')
    op.drop_table('campaigns')
    op.drop_table('decisions')
    op.drop_table('recommendations')
    op.drop_table('opportunities')
    op.drop_table('learning')
    op.drop_index('ix_audit_entity', table_name='audit_events')
    op.drop_table('audit_events')
