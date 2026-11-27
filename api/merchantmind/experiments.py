from collections import defaultdict
from datetime import datetime, timedelta
from random import Random
from statistics import mean
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import and_, select
from sqlalchemy.engine import Connection

from . import models
from .offers import Candidate, stable_seed


Scenario = Literal["profitable", "loss", "inconclusive"]


class Measurement(BaseModel):
    outcome: Literal["profitable", "loss", "inconclusive"]
    reason: str
    treatment_count: int
    holdout_count: int
    treatment_profit_per_customer_paise: int | None
    holdout_profit_per_customer_paise: int | None
    difference_per_customer_paise: int | None
    ci95_low_paise: int | None
    ci95_high_paise: int | None
    estimated_total_profit_paise: int | None
    estimated_total_revenue_paise: int | None
    discount_spend_paise: int
    redemptions: int
    next_action: str


def measure(
    connection: Connection, merchant_id: str, campaign_id: str, candidate: Candidate,
    arms: dict[str, str], delivered: set[str], minimum_per_arm: int, scenario: Scenario,
    integrity_issue: str | None = None, cutoff: datetime | None = None,
) -> Measurement:
    transactions, lines = models.transactions, models.transaction_items
    # read_orders uses an exclusive start and inclusive end; measurement uses [start, end).
    end = min(candidate.ends_at, cutoff) if cutoff else candidate.ends_at
    rows = connection.execute(select(
        transactions.c.customer_id,
        lines.c.quantity * lines.c.unit_price_paise,
        lines.c.quantity * (lines.c.unit_price_paise - lines.c.unit_cost_paise),
    ).join(lines, and_(
        lines.c.merchant_id == transactions.c.merchant_id,
        lines.c.transaction_id == transactions.c.id,
    )).where(
        transactions.c.merchant_id == merchant_id,
        transactions.c.occurred_at >= candidate.starts_at,
        transactions.c.occurred_at < end,
        transactions.c.customer_id.in_(arms),
    ))
    revenue: dict[str, int] = defaultdict(int)
    profit: dict[str, int] = defaultdict(int)
    for customer, sales, contribution in rows:
        revenue[customer] += sales
        profit[customer] += contribution

    treatment = sorted(customer for customer, arm in arms.items() if arm == "treatment")
    holdout = sorted(customer for customer, arm in arms.items() if arm == "holdout")
    rng = Random(stable_seed(merchant_id, campaign_id, "synthetic response"))
    redeemers = []
    if scenario != "inconclusive" and not integrity_issue and end > candidate.starts_at + timedelta(minutes=2):
        pool = sorted(delivered & set(treatment))
        rng.shuffle(pool)
        redeemers = pool[:candidate.redemption_cap]
        for customer in redeemers:
            # The loss fixture explicitly simulates unexpected overtime or waste above the catalogue cost.
            cost = candidate.unit_cost if scenario == "profitable" else (
                candidate.offer_price + max(candidate.unit_cost, 1000)
            )
            revenue[customer] += candidate.offer_price
            profit[customer] += candidate.offer_price - cost

    treatment_profit = [profit[customer] for customer in treatment]
    holdout_profit = [profit[customer] for customer in holdout]
    treatment_mean = mean(treatment_profit) if treatment else None
    holdout_mean = mean(holdout_profit) if holdout else None
    difference = low = high = total_profit = total_revenue = None
    if treatment_mean is not None and holdout_mean is not None:
        difference = treatment_mean - holdout_mean
        total_profit = round(difference * len(treatment))
        total_revenue = round((mean(revenue[customer] for customer in treatment)
                               - mean(revenue[customer] for customer in holdout)) * len(treatment))
        sample_rng = Random(stable_seed(merchant_id, campaign_id, "bootstrap"))
        bootstrap = sorted(
            mean(sample_rng.choices(treatment_profit, k=len(treatment)))
            - mean(sample_rng.choices(holdout_profit, k=len(holdout)))
            for _ in range(1200)
        )
        low, high = round(bootstrap[29]), round(bootstrap[1170])

    if integrity_issue:
        outcome, reason = "inconclusive", integrity_issue
    elif min(len(treatment), len(holdout)) < minimum_per_arm:
        outcome, reason = "inconclusive", f"Fewer than {minimum_per_arm} customers were assigned per arm."
    elif low is None or low <= 0 <= high:
        outcome, reason = "inconclusive", "The 95% interval spans zero."
    elif low > 0:
        outcome, reason = "profitable", "The 95% interval is above zero."
    else:
        outcome, reason = "loss", "The 95% interval is below zero."
    next_action = {
        "profitable": "Retain the strategy in the next ranking and recheck customer exposure.",
        "loss": "Pause this strategy and consider a different one.",
        "inconclusive": "Keep the current strategy preferences and consider a larger eligible sample.",
    }[outcome]
    return Measurement(
        outcome=outcome, reason=reason, treatment_count=len(treatment), holdout_count=len(holdout),
        treatment_profit_per_customer_paise=round(treatment_mean) if treatment_mean is not None else None,
        holdout_profit_per_customer_paise=round(holdout_mean) if holdout_mean is not None else None,
        difference_per_customer_paise=round(difference) if difference is not None else None,
        ci95_low_paise=low, ci95_high_paise=high,
        estimated_total_profit_paise=total_profit, estimated_total_revenue_paise=total_revenue,
        discount_spend_paise=len(redeemers) * candidate.discount_paise, redemptions=len(redeemers),
        next_action=next_action,
    )
