from datetime import datetime, timedelta
from random import Random
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel

from .insights import Order
from .profile_schemas import BusinessProfile

SWITCHBACK_PAIRS = 4


class SwitchbackSlot(BaseModel):
    pair: int
    arm: Literal["treatment", "control"]
    starts_at: AwareDatetime
    ends_at: AwareDatetime


def customer_assignment_reliable(orders: list[Order]) -> bool:
    return sum(order.customer_id is not None for order in orders) * 5 >= len(orders) * 4


def matched_slots(
    profile: BusinessProfile, start: datetime, end: datetime, horizon: datetime, seed: int,
) -> list[SwitchbackSlot]:
    zone = ZoneInfo(profile.timezone)
    local_start, local_end = start.astimezone(zone), end.astimezone(zone)
    hours = {row.weekday: row for row in profile.operating_hours}
    rng = Random(seed)
    slots = []
    pairs = 0
    duration = end - start
    for offset in range(7):
        day = local_start.date() + timedelta(days=offset)
        schedule = hours.get(day.weekday())
        if schedule is None or not schedule.opens_at <= local_start.time() < local_end.time() <= schedule.closes_at:
            continue
        first = datetime.combine(day, local_start.time(), zone)
        second = first + timedelta(days=7)
        if second + duration > horizon:
            continue
        pairs += 1
        treatment = rng.choice((first, second))
        for window in (first, second):
            slots.append(SwitchbackSlot(
                pair=pairs, arm="treatment" if window == treatment else "control",
                starts_at=window, ends_at=window + duration,
            ))
        if pairs == SWITCHBACK_PAIRS:
            return sorted(slots, key=lambda slot: slot.starts_at)
    return []


def treatment_caps(slots: list[SwitchbackSlot], cap: int) -> dict[datetime, int]:
    treatment = sorted(slot.starts_at for slot in slots if slot.arm == "treatment")
    if not treatment:
        return {}
    per_slot, remainder = divmod(cap, len(treatment))
    return {starts_at: per_slot + int(index < remainder) for index, starts_at in enumerate(treatment)}
