from collections import Counter
from datetime import UTC, datetime, time, timedelta
from hashlib import sha256
from math import ceil, floor
from random import Random
from statistics import mean
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import select
from sqlalchemy.engine import Connection, RowMapping

from . import models
from .curated_research import curated_strategies
from .insights import LOOKBACK, RECENT, HourlyBaseline, Order, hourly_summary, item_affinities, read_orders
from .profile_schemas import BusinessProfile, CatalogueItem, Money, Objective
from .research import read_cached
from .research_provider import ResearchContext
from .time_slots import SwitchbackSlot, customer_assignment_reliable, matched_slots, treatment_caps


Strategy = Literal[
    "bundle", "slow_hour", "clearance", "service_bundle", "add_on", "off_peak", "win_back",
    "menu_add_on", "menu_slow_hour", "dairy_repeat",
    "kirana_bundle", "kirana_loyalty",
    "apparel_bundle", "apparel_clearance",
    "objective_bundle", "objective_slow", "objective_revenue", "objective_margin", "objective_win_back", "objective_retention",
]
Segment = Literal["all_opted_in", "repeat", "lapsed", "recent_repeat"]
MINIMUM_PER_ARM = 10
TARGET_PER_ARM = 15
LOW_SAMPLE_PER_ARM = 6
EXPOSURE_LIMIT = 2
EXPOSURE_WINDOW = timedelta(days=7)
STOCK_FRESHNESS = timedelta(hours=4)
SEASONAL_STOCK_FRESHNESS = timedelta(days=1)
QUIET_START, QUIET_END = time(9), time(20)


class Evidence(BaseModel):
    detail: str
    source: Literal["synthetic_demo", "category_prior", "curated", "public_research", "timesfm", "historical_baseline"]
    source_url: str | None = None


class Assumptions(BaseModel):
    baseline_purchase_probability: float
    incremental_purchase_probability: float
    basket_upgrade_probability: float
    expected_slot_orders: float
    learning_preference: int


class OfferItem(CatalogueItem):
    cost_paise: Money = Field(...)


class Candidate(BaseModel):
    strategy: Strategy
    title: str
    category_id: str
    objective: Objective
    items: list[OfferItem]
    segment: Segment
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    discount_bps: int
    redemption_cap: int
    assumptions: Assumptions
    evidence: list[Evidence]
    switchback_slots: list[SwitchbackSlot] = Field(default_factory=list, exclude_if=lambda slots: not slots)

    @property
    def list_price(self) -> int:
        return sum(item.price_paise for item in self.items)

    @property
    def unit_cost(self) -> int:
        return sum(item.cost_paise for item in self.items)

    @property
    def discount_paise(self) -> int:
        return (self.list_price * self.discount_bps + 5000) // 10000

    @property
    def offer_price(self) -> int:
        return self.list_price - self.discount_paise


class Forecast(BaseModel):
    incremental_revenue_paise: int
    incremental_profit_paise: int
    p10_profit_paise: int
    p90_profit_paise: int
    positive_profit_probability: float
    maximum_cost_paise: int
    treatment_size: int


def stable_seed(*parts: object) -> int:
    return int.from_bytes(sha256(repr(parts).encode()).digest()[:8])


def score(candidate: Candidate, treatment_size: int) -> Forecast:
    assumptions = candidate.assumptions
    rng = Random(stable_seed(candidate.model_dump_json(), treatment_size))
    profits, revenues = [], []
    for _ in range(750):
        cap = candidate.redemption_cap
        additional = upgrades = existing = 0
        demand = rng.triangular(.55, 1.45, 1)
        for _ in range(treatment_size):
            draw = rng.random()
            baseline = assumptions.baseline_purchase_probability
            uplift = assumptions.incremental_purchase_probability * demand
            if draw < baseline:
                if rng.random() < assumptions.basket_upgrade_probability:
                    upgrades += 1
                else:
                    existing += 1
            elif draw < baseline + uplift:
                additional += 1
        # Reserve for buyers who would have purchased anyway before counting upside.
        existing = min(existing, cap)
        upgrades = min(upgrades, cap - existing)
        additional = min(additional, cap - existing - upgrades)
        base = candidate.items[0]
        added_revenue = candidate.offer_price - base.price_paise
        added_cost = candidate.unit_cost - base.cost_paise
        revenue = additional * candidate.offer_price + upgrades * added_revenue - existing * candidate.discount_paise
        profit = revenue - additional * candidate.unit_cost - upgrades * added_cost
        revenues.append(revenue)
        profits.append(profit)
    profits.sort()
    return Forecast(
        incremental_revenue_paise=round(mean(revenues)),
        incremental_profit_paise=round(mean(profits)),
        p10_profit_paise=profits[floor(.10 * (len(profits) - 1))],
        p90_profit_paise=profits[ceil(.90 * (len(profits) - 1))],
        positive_profit_probability=sum(profit > 0 for profit in profits) / len(profits),
        maximum_cost_paise=candidate.discount_paise * candidate.redemption_cap,
        treatment_size=treatment_size,
    )


def stock_for(connection: Connection, merchant_id: str, item_id: str, as_of: datetime) -> RowMapping | None:
    stock = models.stock_observations
    return connection.execute(select(stock).where(
        stock.c.merchant_id == merchant_id, stock.c.item_id == item_id, stock.c.observed_at <= as_of,
    ).order_by(stock.c.observed_at.desc()).limit(1)).mappings().one_or_none()


def clearance_stock_issue(stock: RowMapping | None, starts_at: datetime) -> str | None:
    if stock is None or stock["sell_by_at"] is None:
        return "clearance needs a current stock count and sell-by time."
    if not stock["merchant_confirmed"]:
        return "clearance needs fresh merchant-confirmed stock; the latest count is unconfirmed."
    if stock["sell_by_at"] <= starts_at:
        return "the confirmed sell-by window has elapsed."
    if starts_at - stock["observed_at"] > STOCK_FRESHNESS:
        return "the latest confirmed stock count is too old for clearance."
    if stock["quantity_on_hand"] <= 0:
        return "the latest confirmed count shows no stock left for clearance."
    return None


def seasonal_stock_issue(stock: RowMapping | None, at: datetime) -> str | None:
    if stock is None or stock["markdown_ends_at"] is None:
        return "seasonal clearance needs a current stock count and markdown deadline."
    if not stock["merchant_confirmed"]:
        return "the latest seasonal stock count is unconfirmed."
    if stock["markdown_ends_at"] <= at:
        return "the seasonal markdown window has ended."
    if at - stock["observed_at"] >= SEASONAL_STOCK_FRESHNESS:
        return "the latest seasonal stock count is too old."
    if stock["quantity_on_hand"] <= 0:
        return "the latest seasonal stock count shows no units left."
    return None


def eligible_customers(
    connection: Connection, merchant_id: str, segment: Segment, as_of: datetime, send_at: datetime,
    orders: list[Order] | None = None,
) -> list[str]:
    customers, sends = models.customers, models.delivery_events
    exposure = Counter(connection.scalars(select(sends.c.customer_id).where(
        sends.c.merchant_id == merchant_id, sends.c.delivered_at > send_at - EXPOSURE_WINDOW,
        sends.c.delivered_at <= send_at,
    )))
    eligible = [customer for customer in connection.scalars(select(customers.c.id).where(
        customers.c.merchant_id == merchant_id, customers.c.marketing_consent.is_(True),
        customers.c.consent_recorded_at <= as_of,
    ).order_by(customers.c.id)) if exposure[customer] < EXPOSURE_LIMIT]
    if segment == "all_opted_in":
        return eligible

    visits: dict[str, list[datetime]] = {}
    for order in orders if orders is not None else read_orders(connection, merchant_id, as_of - LOOKBACK, as_of):
        if order.customer_id is not None:
            visits.setdefault(order.customer_id, []).append(order.occurred_at)
    if segment == "lapsed":
        return [customer for customer in eligible if customer in visits
                and max(visits[customer]) <= as_of - timedelta(days=28)]
    if segment == "recent_repeat":
        return [customer for customer in eligible if len(visits.get(customer, [])) > 1
                and max(visits[customer]) > as_of - RECENT]
    return [customer for customer in eligible if len(visits.get(customer, [])) > 1]


def spare_redemptions(capacity: int, expected_orders: float, start: datetime, end: datetime) -> int:
    hours = (end - start).total_seconds() / 3600
    return floor(max(0, capacity - expected_orders) * hours)


def switchback_forecast_size(candidate: Candidate) -> int:
    hours = sum(
        (slot.ends_at - slot.starts_at).total_seconds() / 3600
        for slot in candidate.switchback_slots if slot.arm == "treatment"
    )
    return min(TARGET_PER_ARM, round(hours * candidate.assumptions.expected_slot_orders))


def operating_window_issue(
    profile: BusinessProfile, start: datetime, end: datetime, cap: int, expected_orders: float,
) -> str | None:
    zone = ZoneInfo(profile.timezone)
    local_start, local_end = start.astimezone(zone), end.astimezone(zone)
    hours = next((row for row in profile.operating_hours if row.weekday == local_start.weekday()), None)
    if (hours is None or local_start.date() != local_end.date() or
            not max(hours.opens_at, QUIET_START) <= local_start.time() < local_end.time() <= min(hours.closes_at, QUIET_END)):
        return "The window must stay within operating hours and outside quiet hours."
    if cap > spare_redemptions(hours.capacity_per_hour, expected_orders, start, end):
        return "The redemption cap exceeds spare hourly capacity."
    return None


def guardrail_issues(
    connection: Connection, profile: BusinessProfile, candidate: Candidate, as_of: datetime,
) -> list[str]:
    limits = profile.guardrails
    canonical = {item.id: item for item in profile.catalogue}
    issues = []
    if profile.category_id != candidate.category_id or profile.objective != candidate.objective:
        issues.append("The confirmed category or objective changed.")
    if any(
        (current := canonical.get(item.id)) is None or
        (current.kind, current.price_paise, current.cost_paise) != (item.kind, item.price_paise, item.cost_paise)
        for item in candidate.items
    ):
        issues.append("Current catalogue prices and costs must match the offer.")
    if candidate.discount_bps <= 0 or candidate.discount_bps > limits.max_discount_bps or candidate.discount_paise <= 0:
        issues.append("The discount exceeds the allowed cap or rounds to zero.")
    if candidate.offer_price <= 0 or (
        (candidate.offer_price - candidate.unit_cost) * 10000 < limits.min_margin_bps * candidate.offer_price
    ):
        issues.append("The offer falls below the minimum contribution margin.")
    if not 0 < candidate.redemption_cap <= limits.redemption_cap:
        issues.append("The offer exceeds the allowed redemption cap.")
    if candidate.discount_paise * candidate.redemption_cap > limits.budget_paise:
        issues.append("The maximum discount spend exceeds the campaign budget.")

    if candidate.switchback_slots:
        caps = treatment_caps(candidate.switchback_slots, candidate.redemption_cap)
        if candidate.redemption_cap < len(caps):
            issues.append("Each treatment slot needs at least one allowed redemption.")
        windows = [(slot.starts_at, slot.ends_at, caps.get(slot.starts_at, 0)) for slot in candidate.switchback_slots]
    else:
        windows = [(candidate.starts_at, candidate.ends_at, candidate.redemption_cap)]
    for start, end, cap in windows:
        issue = operating_window_issue(profile, start, end, cap, candidate.assumptions.expected_slot_orders)
        if issue and issue not in issues:
            issues.append(issue)
    if candidate.strategy == "clearance":
        item = candidate.items[0]
        stock = stock_for(connection, profile.merchant_id, item.id, as_of)
        issue = clearance_stock_issue(stock, candidate.starts_at)
        if issue:
            issues.append(f"{item.name}: {issue}")
        elif stock["sell_by_at"] < candidate.ends_at or stock["quantity_on_hand"] < candidate.redemption_cap:
            issues.append("The clearance offer exceeds confirmed remaining stock or the recorded sell-by time.")
    if candidate.strategy == "apparel_clearance":
        item = candidate.items[0]
        stock = stock_for(connection, profile.merchant_id, item.id, as_of)
        issue = seasonal_stock_issue(stock, candidate.starts_at)
        if issue:
            issues.append(f"{item.name}: {issue}")
        elif candidate.redemption_cap > stock["quantity_on_hand"]:
            issues.append("The seasonal offer exceeds confirmed remaining stock.")
        elif candidate.ends_at > min(stock["markdown_ends_at"], stock["observed_at"] + SEASONAL_STOCK_FRESHNESS):
            issues.append("The seasonal offer extends beyond the markdown deadline or the stock count's validity.")
    if candidate.strategy == "objective_margin":
        history = read_orders(connection, profile.merchant_id, as_of - LOOKBACK, as_of)
        sales = sum(order.sales_paise for order in history)
        if any(order.cost_paise is None for order in history):
            issues.append("Historical margin is unavailable because some order costs are unknown.")
            return issues
        costs = sum(order.cost_paise for order in history)
        if sales <= 0 or candidate.unit_cost * sales >= costs * candidate.offer_price:
            issues.append("The discounted item margin must exceed the observed historical margin.")
    return issues


def next_window(profile, as_of, horizon, preferred, *, expected_orders: float | None = None):
    zone = ZoneInfo(profile.timezone)
    day = as_of.astimezone(zone).date()
    while day <= horizon.astimezone(zone).date():
        hours = next((row for row in profile.operating_hours if row.weekday == day.weekday()), None)
        if hours:
            earliest = datetime.combine(day, max(hours.opens_at, QUIET_START), zone)
            latest = datetime.combine(day, min(hours.closes_at, QUIET_END), zone)
            hour_start = datetime.combine(day, time(preferred), zone)
            start = max(earliest, hour_start)
            end = min(latest, horizon, hour_start + timedelta(hours=1))
            if as_of < start and end - start >= timedelta(minutes=30):
                window = start.astimezone(UTC), end.astimezone(UTC)
                if expected_orders is None or spare_redemptions(hours.capacity_per_hour, expected_orders, *window):
                    return window
        day += timedelta(days=1)
    return None


def next_window_with_capacity(
    profile: BusinessProfile, as_of: datetime, horizon: datetime, hours: list[HourlyBaseline],
) -> tuple[datetime, datetime] | None:
    return next((
        window for row in hours if (window := next_window(
            profile, as_of, horizon, row.hour, expected_orders=row.orders_per_open_hour,
        ))
    ), None)


# Each category offers distinct tactics; the confirmed objective selects the applicable ones.
PLAYBOOK = {
    "bundle": ("Pair complementary products", ("basket_value", "slow_hours", "repeat_visits"), "all_opted_in", .34),
    "slow_hour": ("Promote a quiet bakery hour", ("slow_hours",), "all_opted_in", .28),
    "clearance": ("Clear verified same-day stock", ("reduce_waste", "slow_hours"), "all_opted_in", .30),
    "service_bundle": ("Pair two salon services", ("basket_value", "slow_hours", "repeat_visits"), "repeat", .33),
    "add_on": ("Offer a complementary service", ("basket_value",), "all_opted_in", .25),
    "off_peak": ("Fill an off-peak appointment slot", ("slow_hours", "repeat_visits", "reduce_waste"), "all_opted_in", .27),
    "win_back": ("Bring back lapsed clients", ("repeat_visits", "slow_hours"), "lapsed", .26),
    "menu_add_on": ("Offer a complementary menu add-on", ("basket_value",), "all_opted_in", .34),
    "menu_slow_hour": ("Promote a quiet dining hour", ("slow_hours",), "all_opted_in", .28),
    "dairy_repeat": ("Invite regular buyers to restock", ("repeat_visits",), "repeat", .29),
    "kirana_bundle": ("Bundle complementary grocery items", ("basket_value",), "all_opted_in", .34),
    "kirana_loyalty": ("Reward recent repeat shoppers", ("repeat_visits",), "recent_repeat", .29),
    "apparel_bundle": ("Bundle complementary apparel items", ("basket_value",), "all_opted_in", .34),
    "apparel_clearance": ("Clear confirmed end-of-season stock", ("reduce_waste",), "all_opted_in", .30),
    "objective_bundle": ("Pair items customers buy together", ("basket_value", "cross_selling"), "all_opted_in", .34),
    "objective_slow": ("Promote a proven quiet hour", ("slow_hours",), "all_opted_in", .28),
    "objective_revenue": ("Promote a proven seller", ("revenue",), "all_opted_in", .30),
    "objective_margin": ("Promote higher-margin items", ("margins",), "all_opted_in", .29),
    "objective_win_back": ("Invite lapsed buyers back", ("reactivation",), "lapsed", .30),
    "objective_retention": ("Reward recent repeat buyers", ("retention", "repeat_visits"), "recent_repeat", .29),
}

RESEARCH_KINDS = {
    "bundle": "bundle", "slow_hour": "off_peak", "clearance": "clearance", "service_bundle": "bundle",
    "add_on": "add_on", "off_peak": "off_peak", "win_back": "win_back",
    "menu_add_on": "add_on", "menu_slow_hour": "off_peak",
    "dairy_repeat": "repeat_visit",
    "kirana_bundle": "bundle", "kirana_loyalty": "repeat_visit",
    "apparel_bundle": "bundle", "apparel_clearance": "clearance",
    "objective_bundle": "bundle", "objective_slow": "off_peak", "objective_revenue": "general",
    "objective_margin": "general", "objective_win_back": "win_back", "objective_retention": "repeat_visit",
}

DINING_CATEGORIES = {"cafe", "restaurant"}
OBSERVED_PAIRS = {"menu_add_on", "kirana_bundle", "apparel_bundle", "objective_bundle"}
PAIRED_STRATEGIES = {"bundle", "service_bundle", "add_on"} | OBSERVED_PAIRS
OBJECTIVE_STRATEGIES = {
    "basket_value": "objective_bundle", "cross_selling": "objective_bundle",
    "slow_hours": "objective_slow", "revenue": "objective_revenue", "margins": "objective_margin",
    "reactivation": "objective_win_back", "retention": "objective_retention",
    "repeat_visits": "objective_retention", "reduce_waste": "clearance",
}
OBSERVED_ITEMS = {"dairy_repeat", "kirana_loyalty", "objective_revenue", "objective_margin",
                  "objective_win_back", "objective_retention", "objective_slow"}


def generate_candidates(connection: Connection, profile: BusinessProfile, as_of: datetime, horizon: datetime,
                        demand_forecast=None, discounts=(800, 1200)):
    if profile.category_id is None:
        return [], ["Confirm your business category in Business profile to generate recommendations."]
    dining = profile.category_id in DINING_CATEGORIES
    dairy = profile.category_id == "dairy"
    kirana = profile.category_id == "kirana"
    apparel = profile.category_id == "apparel"
    if dining:
        strategies = ("menu_add_on", "menu_slow_hour")
    elif dairy:
        strategies = ("dairy_repeat", "clearance")
    elif kirana:
        strategies = ("kirana_bundle", "kirana_loyalty")
    elif apparel:
        strategies = ("apparel_bundle", "apparel_clearance")
    elif profile.category_id == "bakery":
        strategies = ("bundle", "slow_hour", "clearance")
    elif profile.category_id in ("salon", "barbershop"):
        strategies = ("service_bundle", "add_on", "off_peak", "win_back")
    else:
        return [], ["Your business category does not have a recommendation playbook yet."]
    if dairy and profile.objective == "slow_hours":
        strategies = ("objective_slow",)
    fallback = not any(profile.objective in PLAYBOOK[kind][1] for kind in strategies)
    if fallback:
        strategies = (OBJECTIVE_STRATEGIES[profile.objective],)

    orders = read_orders(connection, profile.merchant_id, as_of - LOOKBACK, as_of)
    switchback = not customer_assignment_reliable(orders)
    baselines, _, slow = hourly_summary(profile, as_of - LOOKBACK, as_of, orders)
    hours = sorted(baselines, key=lambda row: (row.orders_per_open_hour, row.hour))
    slow_hours = {row.hour for row in slow}
    products = dining or dairy or kirana or apparel or profile.category_id == "bakery"
    item_kind = "product" if products else "service"
    priced_items = [item for item in profile.catalogue if item.price_paise > 0 and item.kind == item_kind]
    missing_costs = sorted(item.name for item in priced_items if item.cost_paise is None)
    items = {item.id: OfferItem.model_validate(item.model_dump()) for item in priced_items if item.cost_paise is not None}
    catalogue = sorted(items.values(), key=lambda item: (-item.price_paise, item.id))
    affinities = item_affinities(
        orders, {item.id: item.name for item in catalogue}, catalogue_only=dining or kirana or apparel or fallback,
    )
    pairs = [affinity for affinity in affinities if all(item_id in items for item_id in affinity.item_ids)]
    pairs_by_items = {
        frozenset(affinity.item_ids): affinity
        for affinity in pairs
    }
    combos = [
        sorted((items[item_id] for item_id in affinity.item_ids), key=lambda item: -item.price_paise)
        for affinity in pairs
    ]
    learned = models.learning
    preferences = {row["strategy"]: row for row in connection.execute(select(learned).where(
        learned.c.merchant_id == profile.merchant_id, learned.c.category_id == profile.category_id,
    )).mappings()}
    observations = connection.execute(select(models.campaigns.c.snapshot,
        models.campaign_observations.c.delivered_count, models.campaign_observations.c.transaction_ids)
        .join(models.campaign_observations, (models.campaign_observations.c.merchant_id == models.campaigns.c.merchant_id)
              & (models.campaign_observations.c.campaign_id == models.campaigns.c.id))
        .where(models.campaigns.c.merchant_id == profile.merchant_id,
               models.campaigns.c.ends_at <= as_of, models.campaigns.c.scenario.in_(["observed", "synthetic"]))).all()
    context = ResearchContext(profile.taxonomy_version or "", profile.category_id, profile.category_id, profile.objective)
    cached = read_cached(connection, context)
    researched = cached.strategies if cached else curated_strategies(context)
    ranked, blocked = [], []
    zone = ZoneInfo(profile.timezone)
    observed_days = len({order.occurred_at.astimezone(zone).date() for order in orders})
    forecast_hours = []
    if demand_forecast is not None:
        for point in demand_forecast.hours:
            start_at = datetime.fromisoformat(point.starts_at)
            local = start_at.astimezone(zone)
            local_end = (start_at + timedelta(hours=1)).astimezone(zone)
            opening = next((entry for entry in profile.operating_hours if entry.weekday == local.weekday()), None)
            if (opening and as_of < start_at and start_at + timedelta(hours=1) <= horizon
                    and local.date() == local_end.date()
                    and max(opening.opens_at, QUIET_START) <= local.time() < local_end.time()
                    and local_end.time() <= min(opening.closes_at, QUIET_END)):
                forecast_hours.append((start_at, point))
        forecast_hours.sort(key=lambda entry: (entry[1].orders, entry[0]))

    for kind in strategies:
        title, objectives, segment, prior = PLAYBOOK[kind]
        if profile.objective not in objectives:
            continue
        if kind == "bundle" and profile.objective == "repeat_visits":
            segment = "repeat"
        if switchback and (segment != "all_opted_in" or kind in ("clearance", "apparel_clearance")):
            blocked.append(f"{title}: this offer needs reliable customer assignment or a single verified stock window.")
            continue
        preference = preferences.get(kind)
        if preference and preference["retired"]:
            blocked.append(f"{title}: paused after a measured contribution-profit loss.")
            continue
        if missing_costs:
            blocked.append(f"{title}: add current costs for {', '.join(missing_costs)} to include those items.")
        observed_item = kind in OBSERVED_ITEMS
        if kind in OBSERVED_PAIRS:
            if not combos:
                blocked.append(f"{title}: no eligible item pair has enough observed complementary purchases.")
                continue
            variants = combos
        elif kind in PAIRED_STRATEGIES:
            variants = [combos[0] if combos else catalogue[:2]]
        elif kind in ("clearance", "apparel_clearance"):
            variants = [[item] for item in catalogue]
        elif observed_item:
            purchase_counts = Counter(item_id for order in orders for item_id in order.item_ids)
            observed = sorted((item for item in catalogue if purchase_counts[item.id]),
                              key=lambda item: (-purchase_counts[item.id], item.id))
            if kind == "objective_margin":
                observed.sort(key=lambda item: (-(item.price_paise - item.cost_paise) / item.price_paise, item.id))
            if not observed:
                blocked.append(f"{title}: purchase history needs orders for items with known costs.")
                continue
            variants = [[item] for item in observed[:2]]
        else:
            variants = [[item] for item in catalogue[:2]]
        if not variants or not variants[0] or (kind in PAIRED_STRATEGIES and len(variants[0]) < 2):
            blocked.append(f"{title}: the catalogue needs priced items and cost evidence.")
            continue

        capacity_window = None
        if kind not in ("clearance", "apparel_clearance") and (dining or kirana or apparel or observed_item or fallback):
            preferred_hours = slow if kind in ("menu_slow_hour", "objective_slow") else hours
            if not preferred_hours:
                blocked.append(f"{title}: order history does not show a quiet hour.")
                continue
            capacity_window = next_window_with_capacity(profile, as_of, horizon, preferred_hours)
            if capacity_window is None:
                blocked.append(f"{title}: no eligible operating window has spare capacity.")
                continue

        for selected in variants:
            if kind == "clearance":
                item = selected[0]
                start = as_of + timedelta(minutes=5)
                stock = stock_for(connection, profile.merchant_id, item.id, as_of)
                issue = clearance_stock_issue(stock, start)
                if issue:
                    blocked.append(f"{item.name}: {issue}")
                    continue
                local_start = start.astimezone(zone)
                hours_today = next((row for row in profile.operating_hours if row.weekday == local_start.weekday()), None)
                if hours_today is None or local_start.time() < max(hours_today.opens_at, QUIET_START):
                    blocked.append(f"{item.name}: no clearance window remains within operating hours and outside quiet hours.")
                    continue
                next_hour = local_start.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                closing = datetime.combine(local_start.date(), min(hours_today.closes_at, QUIET_END), zone)
                end = min(stock["sell_by_at"], horizon, next_hour, closing)
                if end <= start:
                    blocked.append(f"{item.name}: no clearance window remains within operating hours and outside quiet hours.")
                    continue
            elif kind == "apparel_clearance":
                item = selected[0]
                stock = stock_for(connection, profile.merchant_id, item.id, as_of)
                issue = seasonal_stock_issue(stock, as_of)
                if issue:
                    blocked.append(f"{item.name}: {issue}")
                    continue
                deadline = min(horizon, stock["markdown_ends_at"], stock["observed_at"] + SEASONAL_STOCK_FRESHNESS)
                window = next_window_with_capacity(profile, as_of, deadline, hours)
                if window is None:
                    blocked.append(f"{item.name}: no operating window with spare capacity remains before clearance ends.")
                    continue
                start, end = window
            elif capacity_window is not None:
                start, end = capacity_window
            else:
                window = ((forecast_hours[0][0], forecast_hours[0][0] + timedelta(hours=1))
                          if forecast_hours else
                          next((value for row in hours if (value := next_window(profile, as_of, horizon, row.hour))), None))
                if window is None:
                    blocked.append(f"{title}: no eligible operating window remains in the demo.")
                    continue
                start, end = window
            slots = matched_slots(
                profile, start, end, horizon, stable_seed(profile.merchant_id, as_of.isoformat(), start.isoformat()),
            ) if switchback else []
            if switchback and not slots:
                blocked.append(f"{title}: four comparable time-slot pairs are unavailable before the demo ends.")
                continue
            local = start.astimezone(zone)
            row = next((row for row in baselines if row.hour == local.hour), None)
            forecast_point = next((point for timestamp, point in forecast_hours if timestamp <= start < timestamp + timedelta(hours=1)), None)
            expected_orders = forecast_point.orders if forecast_point else (row.orders_per_open_hour if row else 0)
            capacity_orders = max(expected_orders, forecast_point.p90) if forecast_point else expected_orders
            hour = next((entry for entry in profile.operating_hours if entry.weekday == local.weekday()), None)
            capacity = hour.capacity_per_hour if hour else 0
            slot_count = sum(slot.arm == "treatment" for slot in slots) if switchback else 1
            cap = min(profile.guardrails.redemption_cap, spare_redemptions(capacity, capacity_orders, start, end) * slot_count)
            if kind in ("clearance", "apparel_clearance"):
                cap = min(cap, stock["quantity_on_hand"])

            evidence = [Evidence(
                detail=f"{row.order_count} observed orders over {row.open_hours} open hours for the selected hour."
                if row and row.order_count else "Sparse orders for this hour; uses a category prior.",
                source="synthetic_demo" if row and row.order_count else "category_prior",
            )]
            if 0 < observed_days < 14:
                evidence.append(Evidence(
                    detail=f"Only {observed_days} days with orders. The forecast uses a conservative category prior.",
                    source="category_prior",
                ))
            if forecast_point:
                evidence.append(Evidence(detail=f"TimesFM 3.0 forecasts about {floor(expected_orders + .5)} orders in this hour (P10–P90 {floor(forecast_point.p10)}–{ceil(forecast_point.p90)}); capacity uses the unrounded upper estimate.", source="timesfm"))
            else:
                evidence.append(Evidence(detail="TimesFM forecast unavailable for this window; uses historical hourly demand.", source="historical_baseline"))
            pair = pairs_by_items.get(frozenset(item.id for item in selected))
            if pair:
                evidence.append(Evidence(detail=f"{pair.together_orders} orders included both items.", source="synthetic_demo"))
            if kind == "clearance":
                evidence.append(Evidence(detail=f"Merchant confirmed {stock['quantity_on_hand']} units, sell by {stock['sell_by_at'].isoformat()}.", source="synthetic_demo"))
            if kind == "apparel_clearance":
                evidence.append(Evidence(
                    detail=f"Merchant confirmed {stock['quantity_on_hand']} units. Markdown ends {stock['markdown_ends_at'].isoformat()}.",
                    source="synthetic_demo",
                ))
            if switchback:
                evidence.append(Evidence(
                    detail="Matched time slots compare a simulated public offer with control slots without an offer.",
                    source="synthetic_demo",
                ))
            if observed_item:
                evidence.append(Evidence(
                    detail=f"{purchase_counts[selected[0].id]} orders included this item in the last eight weeks.",
                    source="synthetic_demo",
                ))
            if local.hour in slow_hours:
                evidence.append(Evidence(detail="The observed rate qualifies as a slow hour.", source="synthetic_demo"))
            relevant = next((entry for entry in researched if entry.kind == RESEARCH_KINDS[kind]), None)
            if relevant:
                evidence.append(Evidence(
                    detail=f"{relevant.title} ({relevant.source_title})",
                    source="public_research" if relevant.source_url else "curated",
                    source_url=str(relevant.source_url) if relevant.source_url else None,
                ))
            weight = preference["preference"] if preference else 0
            demand_weight = .75 if observed_days < 14 else 1
            assumptions = Assumptions(
                baseline_purchase_probability=.12 + .18 * min(1, expected_orders / hour.capacity_per_hour)
                if orders and hour else .20,
                incremental_purchase_probability=min(.92, prior * (1 + weight / 100) * demand_weight) if orders else prior * .55,
                basket_upgrade_probability=.65 if kind in ("add_on", "menu_add_on") else .45 if len(selected) > 1 else 0,
                expected_slot_orders=capacity_orders, learning_preference=weight,
            )
            audience = [] if switchback else eligible_customers(connection, profile.merchant_id, segment, as_of, start, orders)
            treatment_size = min(TARGET_PER_ARM, len(audience) // 2)
            if not switchback and treatment_size < 2:
                blocked.append(f"{title}: too few consenting customers in the segment after exposure limits.")
                continue
            for discount in discounts:
                comparable = [ob for ob in observations if
                    ob.snapshot["candidate"]["strategy"] == kind and
                    ob.snapshot["candidate"]["discount_bps"] == discount and
                    {item["id"] for item in ob.snapshot["candidate"]["items"]} == {item.id for item in selected}]
                if comparable:
                    responses = sum(len(ob.transaction_ids) for ob in comparable)
                    delivered = sum(ob.delivered_count for ob in comparable)
                    # A small prior prevents a single campaign from implying certainty.
                    learned_rate = (4 * assumptions.incremental_purchase_probability + responses) / (4 + delivered)
                    adjusted = assumptions.model_copy(update={"incremental_purchase_probability": learned_rate})
                    candidate_evidence = [*evidence, Evidence(detail=f"{responses} recorded offer transactions among {delivered} delivered offers in comparable campaigns; this is response, not proven causal lift.", source="synthetic_demo")]
                else:
                    adjusted, candidate_evidence = assumptions, evidence
                candidate = Candidate(
                    strategy=kind, title=title, category_id=profile.category_id, objective=profile.objective,
                    items=selected, segment=segment, starts_at=slots[0].starts_at if slots else start,
                    ends_at=slots[-1].ends_at if slots else end, discount_bps=discount,
                    redemption_cap=cap, assumptions=adjusted, evidence=candidate_evidence, switchback_slots=slots,
                )
                if (dining or dairy or kirana or apparel or fallback or switchback) and candidate.discount_paise > 0:
                    affordable = profile.guardrails.budget_paise // candidate.discount_paise
                    candidate.redemption_cap = min(cap, affordable)
                if switchback:
                    treatment_size = switchback_forecast_size(candidate)
                    if treatment_size < 2:
                        blocked.append(f"{title}: too little observed traffic for a time-slot forecast.")
                        continue
                issues = guardrail_issues(connection, profile, candidate, as_of)
                if not issues:
                    forecast = score(candidate, treatment_size)
                    if forecast.incremental_profit_paise > 0 and forecast.positive_profit_probability >= .70:
                        if kind != "objective_revenue" or forecast.incremental_revenue_paise > 0:
                            ranked.append((candidate, forecast))
                            continue
                        blocked.append(f"{title}: expected incremental revenue does not increase.")
                        continue
                    issues = ["Expected profit or the 70% probability gate failed."]
                blocked.extend(f"{title}: {issue}" for issue in issues)

    ranked.sort(key=lambda pair: (-pair[1].incremental_profit_paise, pair[1].maximum_cost_paise,
                                  pair[0].strategy, tuple(item.id for item in pair[0].items), pair[0].discount_bps))
    return ranked, sorted(set(blocked))
