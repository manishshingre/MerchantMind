from collections import Counter
from datetime import timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import func, select
from sqlalchemy.engine import Connection

from . import models
from .demo import Database, get_clock, require_demo_mode
from .insights import read_orders
from .profiles import find_merchant

router = APIRouter(prefix="/api/v1/merchants", tags=["growth scorecard"], dependencies=[Depends(require_demo_mode)])
PERIOD = timedelta(days=28)
Unit = Literal["paise", "basis_points", "units"]


class Period(BaseModel):
    starts_after: AwareDatetime
    ends_at: AwareDatetime


class Metric(BaseModel):
    value: int | None = None
    unit: Unit
    numerator: int | None = None
    denominator: int | None = None
    denominator_label: str
    previous_value: int | None = None
    reason: str | None = None


class Scorecard(BaseModel):
    period: Period
    previous_period: Period
    timezone: str
    metrics: dict[str, Metric]


def campaign_metrics(connection: Connection, merchant_id: str, period: Period) -> dict[str, Metric]:
    results, deliveries = models.campaign_results, models.delivery_events
    rows = connection.execute(select(results.c.campaign_id, results.c.result, models.campaigns.c.scenario,
        models.campaign_observations.c.transaction_ids).join(models.campaigns,
        (models.campaigns.c.merchant_id == results.c.merchant_id) & (models.campaigns.c.id == results.c.campaign_id))
        .outerjoin(models.campaign_observations,
        (models.campaign_observations.c.merchant_id == results.c.merchant_id) & (models.campaign_observations.c.campaign_id == results.c.campaign_id)).where(
        results.c.merchant_id == merchant_id, results.c.measured_at > period.starts_after,
        results.c.measured_at <= period.ends_at,
    )).all()
    conclusive = [row.result["estimated_total_profit_paise"] for row in rows
                  if row.result["outcome"] != "inconclusive" and row.result["estimated_total_profit_paise"] is not None]
    counts = dict(connection.execute(select(deliveries.c.campaign_id, func.count()).where(
        deliveries.c.merchant_id == merchant_id, deliveries.c.campaign_id.in_([row.campaign_id for row in rows]),
    ).group_by(deliveries.c.campaign_id)).all())
    completed_with_delivery = [row for row in rows if row.campaign_id in counts
                               and (row.scenario != "observed" or row.transaction_ids is not None)
                               and row.result["outcome"] != "inconclusive"]
    delivered = sum(counts[row.campaign_id] for row in completed_with_delivery)
    redemptions = sum(len(row.transaction_ids) if row.scenario == "observed" else row.result["redemptions"] for row in completed_with_delivery)
    return {
        "campaign_profit": Metric(
            unit="paise", value=sum(conclusive) if conclusive else None,
            numerator=sum(conclusive) if conclusive else None, denominator=len(conclusive),
            denominator_label="conclusive campaigns", reason=None if conclusive else "No conclusive campaign result.",
        ),
        "redemption_rate": Metric(
            unit="basis_points", value=round(redemptions * 10000 / delivered) if delivered else None,
            numerator=redemptions, denominator=delivered, denominator_label="delivered offers in conclusive campaigns",
            reason=None if delivered else "No conclusive customer campaign with recorded deliveries.",
        ),
    }


def waste_for(connection: Connection, merchant_id: str, period: Period) -> tuple[int, int]:
    table = models.recorded_waste
    row = connection.execute(select(func.coalesce(func.sum(table.c.quantity), 0), func.count()).where(
        table.c.merchant_id == merchant_id, table.c.observed_at > period.starts_after, table.c.observed_at <= period.ends_at,
    )).one()
    return row[0], row[1]


@router.get("/{merchant_id}/scorecard")
def scorecard(merchant_id: str, db: Database) -> Scorecard:
    with db.connect() as connection:
        merchant = find_merchant(connection, merchant_id)
        zone = ZoneInfo(merchant["timezone"])
        end = get_clock(connection, merchant_id).as_of.astimezone(zone)
        start, previous_start = end - PERIOD, end - 2 * PERIOD
        current = Period(starts_after=start, ends_at=end)
        previous = Period(starts_after=previous_start, ends_at=start)
        orders = read_orders(connection, merchant_id, start, end)
        past_orders = read_orders(connection, merchant_id, previous_start, start)
        sales = sum(order.sales_paise for order in orders)
        past_sales = sum(order.sales_paise for order in past_orders)
        complete_current = bool(orders) and all(order.item_ids for order in orders)
        complete_past = bool(past_orders) and all(order.item_ids for order in past_orders)
        transactions = models.transactions
        oldest = connection.scalar(select(func.min(transactions.c.occurred_at)).where(
            transactions.c.merchant_id == merchant_id, transactions.c.occurred_at <= end,
        ))
        prior_coverage = oldest is not None and oldest.astimezone(zone).date() <= previous_start.date()
        comparable = complete_current and complete_past and past_sales > 0 and prior_coverage
        identified = Counter(order.customer_id for order in orders if order.customer_id is not None)
        earlier_buyers = set(connection.scalars(select(transactions.c.customer_id).distinct().where(
            transactions.c.merchant_id == merchant_id, transactions.c.customer_id.in_(identified),
            transactions.c.occurred_at <= start,
        )))
        returning = sum(count > 1 or customer in earlier_buyers for customer, count in identified.items())
        waste, waste_records = waste_for(connection, merchant_id, current)
        past_waste, past_waste_records = waste_for(connection, merchant_id, previous)
        metrics = {
            "revenue_growth": Metric(
                unit="basis_points", value=round((sales - past_sales) * 10000 / past_sales) if comparable else None,
                numerator=sales - past_sales if comparable else None, denominator=past_sales if comparable else None,
                denominator_label="previous-period net sales (paise)",
                reason=None if comparable else "Comparable previous-period sales are unavailable.",
            ),
            "average_order_value": Metric(
                unit="paise", value=round(sales / len(orders)) if complete_current else None,
                numerator=sales if complete_current else None, denominator=len(orders), denominator_label="completed orders",
                reason=None if complete_current else "No complete itemized sales for this period.",
            ),
            "repeat_customer_rate": Metric(
                unit="basis_points", value=round(returning * 10000 / len(identified)) if identified else None,
                numerator=returning, denominator=len(identified), denominator_label="identified buyers",
                reason=None if identified else "There are no identified buyers in this period.",
            ),
            "recorded_waste": Metric(
                unit="units", value=waste if waste_records else None,
                previous_value=past_waste if prior_coverage and waste_records and past_waste_records else None,
                numerator=waste if waste_records else None, denominator=waste_records, denominator_label="waste observations",
                reason=None if waste_records else "No waste observations were recorded in this period.",
            ),
            **campaign_metrics(connection, merchant_id, current),
        }
    return Scorecard(period=current, previous_period=previous, timezone=zone.key, metrics=metrics)
