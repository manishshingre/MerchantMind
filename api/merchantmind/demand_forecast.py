"""Demand forecast endpoint backed by a separately deployed TimesFM 3 service."""
from collections import Counter
from datetime import UTC, timedelta
import math
import os
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from .demo import Database, get_clock, require_demo_mode
from .insights import read_orders
from .profiles import find_merchant, load_profile

router = APIRouter(prefix="/api/v1/merchants", tags=["demand forecast"], dependencies=[Depends(require_demo_mode)])


class HourForecast(BaseModel):
    starts_at: str
    orders: float
    p10: float
    p90: float
    is_open: bool = True
    open_from: str | None = None
    open_until: str | None = None


class DemandForecast(BaseModel):
    model: str = "google/timesfm-3.0-pytorch"
    source: str = "synthetic_demo"
    history_hours: int
    hours: list[HourForecast]
    as_of: str | None = None
    profile_version: int | None = None


def predict_values(values: list[int], horizon: int):
    try:
        response = httpx.post(os.getenv("FORECAST_SERVICE_URL", "http://forecast:8001") + "/forecast",
                              json={"values": values, "horizon": horizon}, timeout=300)
        response.raise_for_status()
        points = response.json()["hours"]
        if len(points) != horizon or any(len(row) != 3 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in row) for row in points):
            raise ValueError("Invalid TimesFM response")
        return points
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="TimesFM forecast is unavailable. Start the forecast service and try again.") from exc


@router.get("/{merchant_id}/demand-forecast", response_model=DemandForecast)
def forecast(merchant_id: str, db: Database) -> DemandForecast:
    with db.connect() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id))
        as_of = get_clock(connection, merchant_id).as_of
        # The incomplete current hour must not be used as a complete observation.
        zone = ZoneInfo(profile.timezone)
        end = as_of.astimezone(zone).replace(minute=0, second=0, microsecond=0).astimezone(UTC)
        start = end - timedelta(days=56)
        orders = read_orders(connection, merchant_id, start - timedelta(microseconds=1), end - timedelta(microseconds=1))
    # An empty pre-onboarding period is not known zero demand. Keep sparse merchants on
    # the existing conservative category-prior path instead of forecasting padded zeros.
    if not orders or end - min(order.occurred_at for order in orders) < timedelta(weeks=4):
        raise HTTPException(status_code=503, detail="At least four weeks of observed order history are needed for a TimesFM forecast.")
    counts = Counter(order.occurred_at.astimezone(zone).replace(minute=0, second=0, microsecond=0).astimezone(UTC)
                     for order in orders)
    values = [counts[start + timedelta(hours=i)] for i in range(56 * 24)]
    skip = int(as_of > end)
    points = predict_values(values, 24 + skip)
    hours = []
    for i, row in enumerate(points):
        if i < skip:
            continue
        timestamp = end + timedelta(hours=i)
        local = timestamp.astimezone(ZoneInfo(profile.timezone))
        schedule = next((entry for entry in profile.operating_hours if entry.weekday == local.weekday()), None)
        # A fixed one-hour series can include a partial opening hour.
        if schedule:
            open_at = local.replace(hour=schedule.opens_at.hour, minute=schedule.opens_at.minute, second=0, microsecond=0)
            close_at = local.replace(hour=schedule.closes_at.hour, minute=schedule.closes_at.minute, second=0, microsecond=0)
            period_start, period_end = max(local, open_at), min(local + timedelta(hours=1), close_at)
            fraction = max(0.0, (period_end - period_start).total_seconds() / 3600)
        else:
            fraction = 0.0
        hours.append(HourForecast(starts_at=timestamp.isoformat(), orders=max(0, row[0]) * fraction,
                                  p10=max(0, row[1]) * fraction, p90=max(0, row[2]) * fraction,
                                  is_open=fraction > 0,
                                  open_from=period_start.isoformat() if fraction > 0 else None,
                                  open_until=period_end.isoformat() if fraction > 0 else None))
    return DemandForecast(history_hours=len(values), hours=hours, as_of=as_of.isoformat(), profile_version=profile.version)


@router.get("/{merchant_id}/forecast-backtest")
def backtest(merchant_id: str, db: Database, days: int = Query(default=7, ge=1, le=14)):
    """Rolling daily forecasts evaluated on subsequent open hours, without future leakage."""
    with db.connect() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id))
        as_of = get_clock(connection, merchant_id).as_of
        zone = ZoneInfo(profile.timezone)
        end = as_of.astimezone(zone).replace(minute=0, second=0, microsecond=0).astimezone(UTC)
        cutoff = end - timedelta(days=days)
        training_days = 56 - days
        start = cutoff - timedelta(days=training_days)
        orders = read_orders(connection, merchant_id, start - timedelta(microseconds=1), end - timedelta(microseconds=1))
    if not orders or cutoff - min(order.occurred_at for order in orders) < timedelta(weeks=4):
        raise HTTPException(status_code=503, detail="At least four weeks of pre-test order history are needed for a TimesFM backtest.")
    counts = Counter(order.occurred_at.astimezone(zone).replace(minute=0, second=0, microsecond=0).astimezone(UTC)
                     for order in orders)
    model_error, naive_error, covered = [], [], []
    for day in range(days):
        day_cutoff = cutoff + timedelta(days=day)
        history = [counts[day_cutoff - timedelta(days=training_days) + timedelta(hours=i)] for i in range(training_days * 24)]
        points = predict_values(history, 24)
        for i, (estimate, lower, upper) in enumerate(points):
            at = day_cutoff + timedelta(hours=i)
            local = at.astimezone(zone)
            schedule = next((entry for entry in profile.operating_hours if entry.weekday == local.weekday()), None)
            if not schedule or not schedule.opens_at <= local.time() < schedule.closes_at:
                continue
            actual = counts[at]
            model_error.append(abs(max(0, estimate) - actual))
            naive_error.append(abs(counts[at - timedelta(days=7)] - actual))
            covered.append(lower <= actual <= upper)
    count = len(model_error)
    return {"model": "google/timesfm-3.0-pytorch", "source": "synthetic_demo",
            "holdout_start": cutoff.isoformat(), "holdout_end": end.isoformat(), "days": days,
            "training_days": training_days, "open_hours": count,
            "timesfm_mae_orders": round(sum(model_error) / count, 2) if count else None,
            "weekly_naive_mae_orders": round(sum(naive_error) / count, 2) if count else None,
            "p10_p90_coverage": round(sum(covered) / count, 2) if count else None,
            "note": "Rolling held-out synthetic data is not proof of real-world accuracy or calibrated intervals."}
