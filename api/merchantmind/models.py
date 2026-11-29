from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Table,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

from .database import metadata


merchants = Table(
    "merchants",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("timezone", String(64), nullable=False),
)


def merchant_key():
    return Column("merchant_id", ForeignKey("merchants.id"), primary_key=True)


operating_hours = Table(
    "operating_hours",
    metadata,
    merchant_key(),
    Column("weekday", Integer, primary_key=True),
    Column("opens_at", Time, nullable=False),
    Column("closes_at", Time, nullable=False),
    Column("capacity_per_hour", Integer, nullable=False),
    CheckConstraint("weekday BETWEEN 0 AND 6", name="valid_weekday"),
    CheckConstraint("opens_at < closes_at", name="valid_operating_window"),
    CheckConstraint("capacity_per_hour > 0", name="positive_hourly_capacity"),
)

catalogue_items = Table(
    "catalogue_items",
    metadata,
    merchant_key(),
    Column("id", String(64), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("kind", String(16), nullable=False),
    Column("price_paise", Integer, nullable=False),
    Column("cost_paise", Integer),
    CheckConstraint("kind IN ('product', 'service')", name="valid_catalogue_kind"),
    CheckConstraint("price_paise >= 0 AND cost_paise >= 0", name="nonnegative_catalogue_money"),
)

customers = Table(
    "customers",
    metadata,
    merchant_key(),
    Column("id", String(64), primary_key=True),
    Column("marketing_consent", Boolean, nullable=False),
    Column("consent_recorded_at", DateTime(timezone=True), nullable=False),
)

consent_channels = Table("consent_channels", metadata,
    Column("merchant_id", String(64), primary_key=True), Column("customer_id", String(64), primary_key=True),
    Column("channel", String(16), primary_key=True), Column("consent", Boolean, nullable=False),
    Column("effective_at", DateTime(timezone=True), nullable=False), Column("evidence_reference", String(256), nullable=False),
    ForeignKeyConstraint(["merchant_id", "customer_id"], ["customers.merchant_id", "customers.id"]))

import_commits = Table("import_commits", metadata,
    merchant_key(), Column("fingerprint", String(64), primary_key=True),
    Column("kind", String(32), nullable=False), Column("version", String(8), nullable=False),
    Column("actor", String(64), nullable=False), Column("source_keys", JSONB, nullable=False),
    Column("counts", JSONB, nullable=False), Column("committed_at", DateTime(timezone=True), nullable=False))

transactions = Table(
    "transactions",
    metadata,
    merchant_key(),
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("customer_id", String(64)),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(["merchant_id", "customer_id"], ["customers.merchant_id", "customers.id"]),
    Index("ix_transactions_merchant_time", "merchant_id", "occurred_at", "id"),
)

transaction_items = Table(
    "transaction_items",
    metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("transaction_id", Integer, primary_key=True),
    Column("line_number", Integer, primary_key=True),
    Column("item_id", String(64), nullable=False),
    Column("quantity", Integer, nullable=False),
    Column("unit_price_paise", Integer, nullable=False),
    Column("unit_cost_paise", Integer),
    ForeignKeyConstraint(
        ["merchant_id", "transaction_id"], ["transactions.merchant_id", "transactions.id"]
    ),
    ForeignKeyConstraint(
        ["merchant_id", "item_id"], ["catalogue_items.merchant_id", "catalogue_items.id"]
    ),
    CheckConstraint("quantity > 0 AND line_number > 0", name="positive_transaction_line"),
    CheckConstraint(
        "unit_price_paise >= 0 AND unit_cost_paise >= 0", name="nonnegative_transaction_money"
    ),
)

stock_observations = Table(
    "stock_observations",
    metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("item_id", String(64), primary_key=True),
    Column("observed_at", DateTime(timezone=True), primary_key=True),
    Column("quantity_on_hand", Integer, nullable=False),
    Column("sell_by_at", DateTime(timezone=True)),
    Column("markdown_ends_at", DateTime(timezone=True)),
    Column("merchant_confirmed", Boolean, nullable=False),
    ForeignKeyConstraint(
        ["merchant_id", "item_id"], ["catalogue_items.merchant_id", "catalogue_items.id"]
    ),
    CheckConstraint("quantity_on_hand >= 0", name="nonnegative_stock"),
    CheckConstraint("observed_at < sell_by_at", name="valid_sell_by"),
    CheckConstraint("(sell_by_at IS NULL) <> (markdown_ends_at IS NULL)", name="one_stock_deadline"),
    CheckConstraint("observed_at < markdown_ends_at", name="valid_markdown_end"),
    Index("ix_stock_observations_merchant_time", "merchant_id", "observed_at"),
)

recorded_waste = Table(
    "recorded_waste", metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("item_id", String(64), primary_key=True),
    Column("observed_at", DateTime(timezone=True), primary_key=True),
    Column("quantity", Integer, nullable=False),
    ForeignKeyConstraint(["merchant_id", "item_id"], ["catalogue_items.merchant_id", "catalogue_items.id"]),
    CheckConstraint("quantity >= 0", name="nonnegative_recorded_waste"),
)

demo_clocks = Table(
    "demo_clocks",
    metadata,
    merchant_key(),
    Column("as_of", DateTime(timezone=True), nullable=False),
    Column("available_through", DateTime(timezone=True), nullable=False),
    CheckConstraint("as_of <= available_through", name="valid_demo_clock"),
)

taxonomy_categories = Table(
    "taxonomy_categories",
    metadata,
    Column("taxonomy_version", String(16), primary_key=True),
    Column("id", String(64), primary_key=True),
    Column("name", String(120), nullable=False),
    Column("parent_id", String(64)),
    Column("selectable", Boolean, nullable=False),
    ForeignKeyConstraint(
        ["taxonomy_version", "parent_id"],
        ["taxonomy_categories.taxonomy_version", "taxonomy_categories.id"],
    ),
)

profile_versions = Table(
    "profile_versions",
    metadata,
    merchant_key(),
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("description", String(2000), nullable=False),
    Column("objective", String(32), nullable=False),
    Column("operating_hours", JSONB, nullable=False),
    Column("catalogue", JSONB, nullable=False),
    Column("taxonomy_version", String(16)),
    Column("category_id", String(64)),
    Column("created_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
    ForeignKeyConstraint(
        ["taxonomy_version", "category_id"],
        ["taxonomy_categories.taxonomy_version", "taxonomy_categories.id"],
        match="FULL",
    ),
    CheckConstraint("version > 0", name="positive_profile_version"),
)

guardrail_versions = Table(
    "guardrail_versions",
    metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("max_discount_bps", Integer, nullable=False),
    Column("min_margin_bps", Integer, nullable=False),
    Column("budget_paise", Integer, nullable=False),
    Column("redemption_cap", Integer, nullable=False),
    ForeignKeyConstraint(
        ["merchant_id", "version"], ["profile_versions.merchant_id", "profile_versions.version"]
    ),
    CheckConstraint("max_discount_bps BETWEEN 0 AND 10000", name="valid_discount_cap"),
    CheckConstraint("min_margin_bps BETWEEN 0 AND 10000", name="valid_margin_floor"),
    CheckConstraint("budget_paise >= 0 AND redemption_cap >= 0", name="nonnegative_offer_caps"),
)

research_cache = Table(
    "research_cache",
    metadata,
    Column("taxonomy_version", String(16), primary_key=True),
    Column("category_id", String(64), primary_key=True),
    Column("objective", String(32), primary_key=True),
    Column("provider", String(64), nullable=False),
    Column("retrieved_at", DateTime(timezone=True), nullable=False),
    Column("strategies", JSONB, nullable=False),
    ForeignKeyConstraint(
        ["taxonomy_version", "category_id"],
        ["taxonomy_categories.taxonomy_version", "taxonomy_categories.id"],
    ),
)


opportunities = Table(
    "opportunities", metadata, merchant_key(),
    Column("id", String(64), primary_key=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("objective", String(32), nullable=False),
    Column("blocked", JSONB, nullable=False),
)

recommendations = Table(
    "recommendations", metadata, merchant_key(),
    Column("id", String(64), primary_key=True),
    Column("version", Integer, primary_key=True, autoincrement=False),
    Column("opportunity_id", String(64), nullable=False),
    Column("rank", Integer, nullable=False),
    Column("status", String(16), nullable=False),
    Column("candidate", JSONB, nullable=False),
    Column("forecast", JSONB, nullable=False),
    ForeignKeyConstraint(["merchant_id", "opportunity_id"], ["opportunities.merchant_id", "opportunities.id"]),
)

decisions = Table(
    "decisions", metadata, merchant_key(),
    Column("idempotency_key", String(64), primary_key=True),
    Column("recommendation_id", String(64), nullable=False),
    Column("version", Integer, nullable=False),
    Column("action", String(16), nullable=False),
    Column("request", JSONB, nullable=False),
    Column("response", JSONB, nullable=False),
    Column("decided_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["merchant_id", "recommendation_id", "version"],
        ["recommendations.merchant_id", "recommendations.id", "recommendations.version"],
    ),
)

campaigns = Table(
    "campaigns", metadata, merchant_key(),
    Column("id", String(64), primary_key=True),
    Column("approval_key", String(64), nullable=False),
    Column("starts_at", DateTime(timezone=True), nullable=False),
    Column("ends_at", DateTime(timezone=True), nullable=False),
    Column("status", String(16), nullable=False),
    Column("budget_paise", Integer, nullable=False),
    Column("minimum_per_arm", Integer, nullable=False),
    Column("snapshot", JSONB, nullable=False),
    Column("scenario", String(16), nullable=False),
    Column("integrity_issue", String(240)),
    ForeignKeyConstraint(["merchant_id", "approval_key"], ["decisions.merchant_id", "decisions.idempotency_key"]),
    CheckConstraint("starts_at < ends_at", name="positive_campaign_window"),
    CheckConstraint("budget_paise >= 0", name="nonnegative_campaign_budget"),
)

assignments = Table(
    "assignments", metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("campaign_id", String(64), primary_key=True),
    Column("customer_id", String(64), primary_key=True),
    Column("arm", String(16), nullable=False),
    ForeignKeyConstraint(["merchant_id", "campaign_id"], ["campaigns.merchant_id", "campaigns.id"]),
    ForeignKeyConstraint(["merchant_id", "customer_id"], ["customers.merchant_id", "customers.id"]),
    CheckConstraint("arm IN ('treatment', 'holdout')", name="valid_experiment_arm"),
)

delivery_events = Table(
    "delivery_events", metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("campaign_id", String(64), primary_key=True),
    Column("customer_id", String(64), primary_key=True),
    Column("approval_key", String(64), nullable=False),
    Column("delivered_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["merchant_id", "campaign_id", "customer_id"],
        ["assignments.merchant_id", "assignments.campaign_id", "assignments.customer_id"],
    ),
    ForeignKeyConstraint(["merchant_id", "approval_key"], ["decisions.merchant_id", "decisions.idempotency_key"]),
    Index("ix_delivery_customer_time", "merchant_id", "customer_id", "delivered_at"),
)

campaign_results = Table(
    "campaign_results", metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("campaign_id", String(64), primary_key=True),
    Column("measured_at", DateTime(timezone=True), nullable=False),
    Column("result", JSONB, nullable=False),
    ForeignKeyConstraint(["merchant_id", "campaign_id"], ["campaigns.merchant_id", "campaigns.id"]),
)

campaign_observations = Table(
    "campaign_observations", metadata,
    Column("merchant_id", String(64), primary_key=True),
    Column("campaign_id", String(64), primary_key=True),
    Column("transaction_ids", JSONB, nullable=False),
    Column("delivered_count", Integer, nullable=False),
    Column("recorded_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(["merchant_id", "campaign_id"], ["campaigns.merchant_id", "campaigns.id"]),
)

offer_posteriors = Table(
    "offer_posteriors", metadata, merchant_key(),
    Column("category_id", String(64), primary_key=True),
    Column("objective", String(32), primary_key=True),
    Column("arm", String(64), primary_key=True),
    Column("wins", Integer, nullable=False),
    Column("losses", Integer, nullable=False),
    CheckConstraint("wins >= 0 AND losses >= 0", name="nonnegative_offer_outcomes"),
)

learning = Table(
    "learning", metadata, merchant_key(),
    Column("category_id", String(64), primary_key=True),
    Column("strategy", String(32), primary_key=True),
    Column("preference", Integer, nullable=False),
    Column("observations", Integer, nullable=False),
    Column("retired", Boolean, nullable=False),
)

audit_events = Table(
    "audit_events", metadata, merchant_key(),
    Column("id", String(64), primary_key=True),
    Column("entity_id", String(64), nullable=False),
    Column("event", String(32), nullable=False),
    Column("occurred_at", DateTime(timezone=True), nullable=False),
    Column("detail", JSONB, nullable=False),
    Index("ix_audit_entity", "merchant_id", "entity_id", "occurred_at"),
)
