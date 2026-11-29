from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from itertools import combinations
from statistics import median
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.engine import Connection

from . import models
from .demo import Database, get_clock, require_demo_mode
from .profile_schemas import BusinessProfile
from .profiles import find_merchant, load_profile


LOOKBACK = timedelta(weeks=8)
RECENT = timedelta(weeks=4)
MIN_OPEN_HOURS = 4
SLOW_FRACTION = 0.7

router = APIRouter(prefix="/api/v1/merchants", tags=["growth insights"], dependencies=[Depends(require_demo_mode)])


class HourlyBaseline(BaseModel):
    hour: int
    open_hours: float
    order_count: int
    orders_per_open_hour: float


class ItemAffinity(BaseModel):
    item_ids: tuple[str, str]
    item_names: tuple[str, str]
    item_order_counts: tuple[int, int]
    together_orders: int
    lift: float


class CustomerSegment(BaseModel):
    segment: Literal["recent_repeat", "recent_first_time", "lapsed"]
    customer_count: int
    opted_in_count: int


class Insights(BaseModel):
    source: Literal["synthetic_demo"] = "synthetic_demo"
    period_start: datetime
    as_of: datetime
    timezone: str
    order_count: int
    sales_paise: int
    average_basket_paise: int | None
    hourly_baselines: list[HourlyBaseline]
    typical_orders_per_open_hour: float | None
    slow_slots: list[HourlyBaseline]
    item_affinities: list[ItemAffinity]
    identified_customers: int
    customer_segments: list[CustomerSegment]


@dataclass
class Order:
    occurred_at: datetime
    customer_id: str | None
    item_ids: set[str] = field(default_factory=set)
    sales_paise: int = 0
    cost_paise: int | None = 0


def read_orders(connection: Connection, merchant_id: str, start: datetime, end: datetime) -> list[Order]:
    transactions, lines = models.transactions, models.transaction_items
    rows = connection.execute(
        select(
            transactions.c.id, transactions.c.occurred_at, transactions.c.customer_id,
            lines.c.item_id, lines.c.quantity, lines.c.unit_price_paise, lines.c.unit_cost_paise,
        )
        .outerjoin(lines, and_(
            lines.c.merchant_id == transactions.c.merchant_id,
            lines.c.transaction_id == transactions.c.id,
        ))
        .where(
            transactions.c.merchant_id == merchant_id,
            transactions.c.occurred_at > start,
            transactions.c.occurred_at <= end,
        )
    )
    orders: dict[int, Order] = {}
    for order_id, occurred_at, customer_id, item_id, quantity, unit_price, unit_cost in rows:
        if order_id not in orders:
            orders[order_id] = Order(occurred_at, customer_id)
        if item_id is not None:
            orders[order_id].item_ids.add(item_id)
            orders[order_id].sales_paise += quantity * unit_price
            if unit_cost is None:
                orders[order_id].cost_paise = None
            elif orders[order_id].cost_paise is not None:
                orders[order_id].cost_paise += quantity * unit_cost
    return list(orders.values())


def hourly_summary(
    profile: BusinessProfile, start: datetime, end: datetime, orders: list[Order]
) -> tuple[list[HourlyBaseline], float | None, list[HourlyBaseline]]:
    zone = ZoneInfo(profile.timezone)
    start, end = start.astimezone(zone), end.astimezone(zone)
    schedule = {window.weekday: (window.opens_at, window.closes_at) for window in profile.operating_hours}
    exposure: Counter[int] = Counter()
    current_day = start.date()
    while current_day <= end.date():
        if window := schedule.get(current_day.weekday()):
            opens = max(start, datetime.combine(current_day, window[0], zone))
            closes = min(end, datetime.combine(current_day, window[1], zone))
            while opens < closes:
                next_hour = min(closes, opens.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
                exposure[opens.hour] += (next_hour - opens).total_seconds() / 3600
                opens = next_hour
        current_day += timedelta(days=1)

    counts: Counter[int] = Counter()
    for order in orders:
        local = order.occurred_at.astimezone(zone)
        window = schedule.get(local.weekday())
        if local < end and window and window[0] <= local.time() < window[1]:
            counts[local.hour] += 1

    rates = {hour: counts[hour] / hours for hour, hours in sorted(exposure.items())}
    eligible = {hour: rate for hour, rate in rates.items() if exposure[hour] >= MIN_OPEN_HOURS}
    typical = median(eligible.values()) if eligible else None
    baselines = {
        hour: HourlyBaseline(
            hour=hour, open_hours=round(exposure[hour], 2), order_count=counts[hour],
            orders_per_open_hour=round(rate, 2),
        )
        for hour, rate in rates.items()
    }
    slow = [hour for hour, rate in eligible.items() if typical is not None and rate < typical * SLOW_FRACTION]
    slow.sort(key=lambda hour: (eligible[hour], hour))
    return list(baselines.values()), round(typical, 2) if typical is not None else None, [
        baselines[hour] for hour in slow
    ]


def item_affinities(
    orders: list[Order], item_names: dict[str, str], *, catalogue_only: bool = False,
) -> list[ItemAffinity]:
    singles: Counter[str] = Counter()
    pairs: Counter[tuple[str, str]] = Counter()
    for order in orders:
        singles.update(order.item_ids)
        pairs.update(combinations(sorted(order.item_ids), 2))

    affinities = []
    for (first, second), together in pairs.items():
        if catalogue_only and (first not in item_names or second not in item_names):
            continue
        lift = together * len(orders) / (singles[first] * singles[second])
        if together >= 5 and lift > 1:
            affinities.append(ItemAffinity(
                item_ids=(first, second),
                item_names=(item_names.get(first, first), item_names.get(second, second)),
                item_order_counts=(singles[first], singles[second]),
                together_orders=together,
                lift=round(lift, 2),
            ))
    return sorted(affinities, key=lambda row: (-row.together_orders, -row.lift, row.item_ids))[:5]


def customer_segments(orders: list[Order], end: datetime, opted_in: set[str]) -> list[CustomerSegment]:
    visits: dict[str, list[datetime]] = defaultdict(list)
    for order in orders:
        if order.customer_id is not None:
            visits[order.customer_id].append(order.occurred_at)

    segments = [
        CustomerSegment(segment="recent_repeat", customer_count=0, opted_in_count=0),
        CustomerSegment(segment="recent_first_time", customer_count=0, opted_in_count=0),
        CustomerSegment(segment="lapsed", customer_count=0, opted_in_count=0),
    ]
    repeat, first_time, lapsed = segments
    for customer_id, times in visits.items():
        if max(times) <= end - RECENT:
            segment = lapsed
        elif len(times) > 1:
            segment = repeat
        else:
            segment = first_time
        segment.customer_count += 1
        segment.opted_in_count += customer_id in opted_in
    return segments


@router.get("/{merchant_id}/insights")
def read_insights(merchant_id: str, db: Database) -> Insights:
    with db.connect() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id))
        end = get_clock(connection, merchant_id).as_of
        start = end - LOOKBACK
        orders = read_orders(connection, merchant_id, start, end)
        customers = models.customers
        opted_in = set(connection.scalars(select(customers.c.id).where(
            customers.c.merchant_id == merchant_id,
            customers.c.marketing_consent.is_(True),
            customers.c.consent_recorded_at <= end,
        )))

    baselines, typical, slow = hourly_summary(profile, start, end, orders)
    segments = customer_segments(orders, end, opted_in)
    sales_paise = sum(order.sales_paise for order in orders)
    count = len(orders)
    return Insights(
        period_start=start, as_of=end, timezone=profile.timezone, order_count=count,
        sales_paise=sales_paise, average_basket_paise=(2 * sales_paise + count) // (2 * count) if count else None,
        hourly_baselines=baselines, typical_orders_per_open_hour=typical, slow_slots=slow,
        item_affinities=item_affinities(orders, {item.id: item.name for item in profile.catalogue}),
        identified_customers=sum(segment.customer_count for segment in segments),
        customer_segments=segments,
    )
