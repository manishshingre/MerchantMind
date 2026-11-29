from collections import Counter
from datetime import UTC, datetime, time, timedelta
from hashlib import sha256
from math import ceil, floor
from random import Random
from statistics import mean
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel
from sqlalchemy import select
from sqlalchemy.engine import Connection

from . import models
from .curated_research import curated_strategies
from .insights import LOOKBACK, Order, hourly_summary, item_affinities, read_orders
from .profile_schemas import BusinessProfile, CatalogueItem, Objective
from .research import read_cached
from .research_provider import ResearchContext


Strategy = Literal["bundle", "slow_hour", "clearance", "service_bundle", "add_on", "off_peak", "win_back"]
Segment = Literal["all_opted_in", "repeat", "lapsed"]
MINIMUM_PER_ARM = 10
TARGET_PER_ARM = 15
LOW_SAMPLE_PER_ARM = 6
EXPOSURE_LIMIT = 2
EXPOSURE_WINDOW = timedelta(days=7)
STOCK_FRESHNESS = timedelta(hours=4)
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


class Candidate(BaseModel):
    strategy: Strategy
    title: str
    category_id: str
    objective: Objective
    items: list[CatalogueItem]
    segment: Segment
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    discount_bps: int
    redemption_cap: int
    assumptions: Assumptions
    evidence: list[Evidence]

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


def stock_for(connection: Connection, merchant_id: str, item_id: str, as_of: datetime):
    stock = models.stock_observations
    return connection.execute(select(stock).where(
        stock.c.merchant_id == merchant_id, stock.c.item_id == item_id, stock.c.observed_at <= as_of,
    ).order_by(stock.c.observed_at.desc()).limit(1)).mappings().one_or_none()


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
        visits.setdefault(order.customer_id, []).append(order.occurred_at)
    if segment == "lapsed":
        return [customer for customer in eligible if customer in visits
                and max(visits[customer]) <= as_of - timedelta(days=28)]
    return [customer for customer in eligible if len(visits.get(customer, [])) > 1]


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

    zone = ZoneInfo(profile.timezone)
    local_start, local_end = candidate.starts_at.astimezone(zone), candidate.ends_at.astimezone(zone)
    hours = next((row for row in profile.operating_hours if row.weekday == local_start.weekday()), None)
    if (hours is None or local_start.date() != local_end.date() or
            not max(hours.opens_at, QUIET_START) <= local_start.time() < local_end.time() <= min(hours.closes_at, QUIET_END)):
        issues.append("The window must stay within operating hours and outside quiet hours.")
    else:
        duration = (candidate.ends_at - candidate.starts_at).total_seconds() / 3600
        max_redemptions = floor(max(0, hours.capacity_per_hour - candidate.assumptions.expected_slot_orders) * duration)
        if candidate.redemption_cap > max_redemptions:
            issues.append("The redemption cap exceeds spare hourly capacity.")
    if candidate.strategy == "clearance":
        stock = stock_for(connection, profile.merchant_id, candidate.items[0].id, as_of)
        if (stock is None or not stock["merchant_confirmed"] or
                candidate.starts_at - stock["observed_at"] > STOCK_FRESHNESS or
                stock["sell_by_at"] < candidate.ends_at or stock["quantity_on_hand"] < candidate.redemption_cap):
            issues.append("Clearance needs fresh confirmed remaining stock through the sell-by time.")
    return issues


def next_window(profile, as_of, horizon, preferred):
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
                return start.astimezone(UTC), end.astimezone(UTC)
        day += timedelta(days=1)
    return None


# Each category offers distinct tactics; the confirmed objective selects the applicable ones.
PLAYBOOK = {
    "bundle": ("Pair complementary products", ("basket_value", "slow_hours", "repeat_visits"), "all_opted_in", .34),
    "slow_hour": ("Promote a quiet bakery hour", ("slow_hours",), "all_opted_in", .28),
    "clearance": ("Clear verified same-day stock", ("reduce_waste", "slow_hours"), "all_opted_in", .30),
    "service_bundle": ("Pair two salon services", ("basket_value", "slow_hours", "repeat_visits"), "repeat", .33),
    "add_on": ("Offer a complementary service", ("basket_value",), "all_opted_in", .25),
    "off_peak": ("Fill an off-peak appointment slot", ("slow_hours", "repeat_visits", "reduce_waste"), "all_opted_in", .27),
    "win_back": ("Bring back lapsed clients", ("repeat_visits", "slow_hours"), "lapsed", .26),
}

RESEARCH_KINDS = {
    "bundle": "bundle", "slow_hour": "off_peak", "clearance": "clearance", "service_bundle": "bundle",
    "add_on": "add_on", "off_peak": "off_peak", "win_back": "win_back",
}


def generate_candidates(connection: Connection, profile: BusinessProfile, as_of: datetime, horizon: datetime,
                        demand_forecast=None):
    if profile.category_id not in ("bakery", "salon", "barbershop"):
        return [], ["Confirm a bakery, beauty salon, or barbershop category to use its demo playbook."]

    orders = read_orders(connection, profile.merchant_id, as_of - LOOKBACK, as_of)
    baselines, _, slow = hourly_summary(profile, as_of - LOOKBACK, as_of, orders)
    hours = sorted(baselines, key=lambda row: (row.orders_per_open_hour, row.hour))
    slow_hours = {row.hour for row in slow}
    items = {item.id: item for item in profile.catalogue if item.price_paise > 0}
    products = profile.category_id == "bakery"
    catalogue = sorted((item for item in items.values() if item.kind == ("product" if products else "service")),
                       key=lambda item: (-item.price_paise, item.id))
    affinities = item_affinities(orders, {item.id: item.name for item in catalogue})
    item_ids = {item.id for item in catalogue}
    pair = next((affinity for affinity in affinities if set(affinity.item_ids) <= item_ids), None)
    if pair:
        combo = sorted((items[item_id] for item_id in pair.item_ids), key=lambda item: -item.price_paise)
    else:
        combo = catalogue[:2]
    learned = models.learning
    preferences = {row["strategy"]: row for row in connection.execute(select(learned).where(
        learned.c.merchant_id == profile.merchant_id, learned.c.category_id == profile.category_id,
    )).mappings()}
    strategies = ("bundle", "slow_hour", "clearance") if products else ("service_bundle", "add_on", "off_peak", "win_back")
    context = ResearchContext(profile.taxonomy_version or "", profile.category_id, profile.category_id, profile.objective)
    cached = read_cached(connection, context)
    researched = cached.strategies if cached else curated_strategies(context)
    ranked, blocked = [], []
    zone = ZoneInfo(profile.timezone)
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
        preference = preferences.get(kind)
        if preference and preference["retired"]:
            blocked.append(f"{title}: paused after a measured contribution-profit loss.")
            continue
        variants = [combo] if kind in ("bundle", "service_bundle", "add_on") else [[item] for item in catalogue[:2]]
        if kind == "clearance":
            variants = [[item] for item in catalogue]
        if not variants or not variants[0] or (kind in ("bundle", "service_bundle", "add_on") and len(combo) < 2):
            blocked.append(f"{title}: the catalogue needs priced items and cost evidence.")
            continue

        for selected in variants:
            if kind == "clearance":
                stock = stock_for(connection, profile.merchant_id, selected[0].id, as_of)
                if stock is None or not stock["merchant_confirmed"] or stock["quantity_on_hand"] <= 0 or as_of - stock["observed_at"] > STOCK_FRESHNESS:
                    blocked.append(f"{selected[0].name}: clearance needs fresh merchant-confirmed stock.")
                    continue
                start = as_of + timedelta(minutes=5)
                next_hour = start.astimezone(zone).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
                end = min(stock["sell_by_at"], horizon, next_hour)
                if end <= start:
                    blocked.append(f"{selected[0].name}: the confirmed sell-by window has elapsed.")
                    continue
                window = (start, end)
            else:
                window = ((forecast_hours[0][0], forecast_hours[0][0] + timedelta(hours=1))
                          if forecast_hours else
                          next((value for row in hours if (value := next_window(profile, as_of, horizon, row.hour))), None))
                if window is None:
                    blocked.append(f"{title}: no eligible operating window remains in the demo.")
                    continue
                start, end = window
            local = start.astimezone(zone)
            row = next((row for row in baselines if row.hour == local.hour), None)
            forecast_point = next((point for timestamp, point in forecast_hours if timestamp <= start < timestamp + timedelta(hours=1)), None)
            expected_orders = forecast_point.orders if forecast_point else (row.orders_per_open_hour if row else 0)
            capacity_orders = max(expected_orders, forecast_point.p90) if forecast_point else expected_orders
            hour = next((entry for entry in profile.operating_hours if entry.weekday == local.weekday()), None)
            duration = (end - start).total_seconds() / 3600
            cap = min(profile.guardrails.redemption_cap, floor(max(0, (hour.capacity_per_hour if hour else 0) - capacity_orders) * duration))
            if kind == "clearance":
                cap = min(cap, stock["quantity_on_hand"])

            evidence = [Evidence(
                detail=f"{row.order_count} observed orders over {row.open_hours} open hours for the selected hour."
                if row and row.order_count else "Sparse orders for this hour; uses a category prior.",
                source="synthetic_demo" if row and row.order_count else "category_prior",
            )]
            if forecast_point:
                evidence.append(Evidence(detail=f"TimesFM 3.0 forecasts about {floor(expected_orders + .5)} orders in this hour (P10–P90 {floor(forecast_point.p10)}–{ceil(forecast_point.p90)}); capacity uses the unrounded upper estimate.", source="timesfm"))
            else:
                evidence.append(Evidence(detail="TimesFM forecast unavailable for this window; uses historical hourly demand.", source="historical_baseline"))
            if pair and len(selected) == 2:
                evidence.append(Evidence(detail=f"{pair.together_orders} orders included both items.", source="synthetic_demo"))
            if kind == "clearance":
                evidence.append(Evidence(detail=f"Merchant confirmed {stock['quantity_on_hand']} units, sell by {stock['sell_by_at'].isoformat()}.", source="synthetic_demo"))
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
            assumptions = Assumptions(
                baseline_purchase_probability=.12 + .18 * min(1, expected_orders / hour.capacity_per_hour)
                if orders and hour else .20,
                incremental_purchase_probability=min(.92, prior * (1 + weight / 100)) if orders else prior * .55,
                basket_upgrade_probability=.65 if kind == "add_on" else .45 if len(selected) > 1 else 0,
                expected_slot_orders=capacity_orders, learning_preference=weight,
            )
            audience = eligible_customers(connection, profile.merchant_id, segment, as_of, start, orders)
            treatment_size = min(TARGET_PER_ARM, len(audience) // 2)
            if treatment_size < 2:
                blocked.append(f"{title}: too few consenting customers in the segment after exposure limits.")
                continue
            for discount in (800, 1200):
                candidate = Candidate(
                    strategy=kind, title=title, category_id=profile.category_id, objective=profile.objective,
                    items=selected, segment=segment, starts_at=start, ends_at=end, discount_bps=discount,
                    redemption_cap=cap, assumptions=assumptions, evidence=evidence,
                )
                issues = guardrail_issues(connection, profile, candidate, as_of)
                if not issues:
                    forecast = score(candidate, treatment_size)
                    if forecast.incremental_profit_paise > 0 and forecast.positive_profit_probability >= .70:
                        ranked.append((candidate, forecast))
                        continue
                    issues = ["Expected profit or the 70% probability gate failed."]
                blocked.extend(f"{title}: {issue}" for issue in issues)

    ranked.sort(key=lambda pair: (-pair[1].incremental_profit_paise, pair[1].maximum_cost_paise,
                                  pair[0].strategy, tuple(item.id for item in pair[0].items), pair[0].discount_bps))
    return ranked, sorted(set(blocked))
