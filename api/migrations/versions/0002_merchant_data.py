"""Add merchant data and demo clocks

Revision ID: 0002
Revises: 0001
"""

from typing import Sequence

from alembic import op
import sqlalchemy as sa


revision: str = '0002'
down_revision: str | Sequence[str] | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'merchants',
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('timezone', sa.String(length=64), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table(
        'catalogue_items',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('kind', sa.String(length=16), nullable=False),
        sa.Column('price_paise', sa.Integer(), nullable=False),
        sa.Column('cost_paise', sa.Integer(), nullable=False),
        sa.CheckConstraint("kind IN ('product', 'service')", name='valid_catalogue_kind'),
        sa.CheckConstraint('price_paise >= 0 AND cost_paise >= 0', name='nonnegative_catalogue_money'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id')
    )
    op.create_table(
        'customers',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('marketing_consent', sa.Boolean(), nullable=False),
        sa.Column('consent_recorded_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id')
    )
    op.create_table(
        'demo_clocks',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('as_of', sa.DateTime(timezone=True), nullable=False),
        sa.Column('available_through', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('as_of <= available_through', name='valid_demo_clock'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id')
    )
    op.create_table(
        'operating_hours',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('weekday', sa.Integer(), nullable=False),
        sa.Column('opens_at', sa.Time(), nullable=False),
        sa.Column('closes_at', sa.Time(), nullable=False),
        sa.Column('capacity_per_hour', sa.Integer(), nullable=False),
        sa.CheckConstraint('capacity_per_hour > 0', name='positive_hourly_capacity'),
        sa.CheckConstraint('opens_at < closes_at', name='valid_operating_window'),
        sa.CheckConstraint('weekday BETWEEN 0 AND 6', name='valid_weekday'),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'weekday')
    )
    op.create_table(
        'stock_observations',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('item_id', sa.String(length=64), nullable=False),
        sa.Column('observed_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('quantity_on_hand', sa.Integer(), nullable=False),
        sa.Column('sell_by_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('merchant_confirmed', sa.Boolean(), nullable=False),
        sa.CheckConstraint('observed_at < sell_by_at', name='valid_sell_by'),
        sa.CheckConstraint('quantity_on_hand >= 0', name='nonnegative_stock'),
        sa.ForeignKeyConstraint(['merchant_id', 'item_id'], ['catalogue_items.merchant_id', 'catalogue_items.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'item_id', 'observed_at')
    )
    op.create_index(
        'ix_stock_observations_merchant_time',
        'stock_observations',
        ['merchant_id', 'observed_at'], unique=False,
    )
    op.create_table(
        'transactions',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('id', sa.Integer(), autoincrement=False, nullable=False),
        sa.Column('customer_id', sa.String(length=64), nullable=False),
        sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['merchant_id', 'customer_id'], ['customers.merchant_id', 'customers.id']),
        sa.ForeignKeyConstraint(['merchant_id'], ['merchants.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'id')
    )
    op.create_index(
        'ix_transactions_merchant_time',
        'transactions',
        ['merchant_id', 'occurred_at', 'id'], unique=False,
    )
    op.create_table(
        'transaction_items',
        sa.Column('merchant_id', sa.String(length=64), nullable=False),
        sa.Column('transaction_id', sa.Integer(), nullable=False),
        sa.Column('line_number', sa.Integer(), nullable=False),
        sa.Column('item_id', sa.String(length=64), nullable=False),
        sa.Column('quantity', sa.Integer(), nullable=False),
        sa.Column('unit_price_paise', sa.Integer(), nullable=False),
        sa.Column('unit_cost_paise', sa.Integer(), nullable=False),
        sa.CheckConstraint('quantity > 0 AND line_number > 0', name='positive_transaction_line'),
        sa.CheckConstraint('unit_price_paise >= 0 AND unit_cost_paise >= 0', name='nonnegative_transaction_money'),
        sa.ForeignKeyConstraint(['merchant_id', 'item_id'], ['catalogue_items.merchant_id', 'catalogue_items.id']),
        sa.ForeignKeyConstraint(['merchant_id', 'transaction_id'], ['transactions.merchant_id', 'transactions.id']),
        sa.PrimaryKeyConstraint('merchant_id', 'transaction_id', 'line_number')
    )


def downgrade() -> None:
    op.drop_table('transaction_items')
    op.drop_index('ix_transactions_merchant_time', table_name='transactions')
    op.drop_table('transactions')
    op.drop_index('ix_stock_observations_merchant_time', table_name='stock_observations')
    op.drop_table('stock_observations')
    op.drop_table('operating_hours')
    op.drop_table('demo_clocks')
    op.drop_table('customers')
    op.drop_table('catalogue_items')
    op.drop_table('merchants')
