"""Install the deterministic Stage 1 demo fixtures."""

from datetime import UTC, datetime, time, timedelta
from random import Random
from typing import NamedTuple
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine

from . import config, models
from .database import engine


ZONE = ZoneInfo("Asia/Kolkata")
INITIAL_TIME = datetime(2026, 11, 22, 18, tzinfo=ZONE)
HISTORY_START = INITIAL_TIME - timedelta(weeks=8)
DEMO_END = INITIAL_TIME + timedelta(days=14)
FIXTURE_SEED = "merchantmind-stage-1-v1"


class Item(NamedTuple):
    id: str
    name: str
    price_paise: int
    cost_paise: int


class Fixture(NamedTuple):
    id: str
    name: str
    kind: str
    weekdays: range
    opens: int
    closes: int
    capacity: int
    items: tuple[Item, ...]
    slow_hour: int
    orders_per_hour: tuple[int, int]


FIXTURES = (
    Fixture(
        "bakery", "Morning Crumb Bakery", "product", range(7), 8, 20, 20,
        (
            Item("croissant", "Butter croissant", 9000, 3500),
            Item("coffee", "Filter coffee", 6500, 2000),
            Item("sourdough", "Sourdough loaf", 18500, 8200),
            Item("bun", "Cardamom bun", 7000, 2800),
            Item("brownie", "Chocolate brownie", 8500, 3300),
        ),
        15, (3, 6),
    ),
    Fixture(
        "salon", "Corner Chair Salon", "service", range(1, 7), 10, 20, 6,
        (
            Item("haircut", "Haircut", 35000, 12500),
            Item("beard-trim", "Beard trim", 16000, 5000),
            Item("hair-wash", "Hair wash", 18000, 6500),
            Item("head-massage", "Head massage", 29000, 11000),
        ),
        14, (2, 4),
    ),
)


def fixture_rows(fixture: Fixture) -> dict:
    merchant_id = fixture.id
    rng = Random(f"{FIXTURE_SEED}:{merchant_id}")
    customer_ids = [f"customer-{number:03}" for number in range(1, 121)]
    rows = {
        models.merchants: [
            dict(id=merchant_id, name=fixture.name, timezone=ZONE.key)
        ],
        models.demo_clocks: [
            dict(
                merchant_id=merchant_id,
                as_of=INITIAL_TIME.astimezone(UTC),
                available_through=DEMO_END.astimezone(UTC),
            )
        ],
        models.operating_hours: [
            dict(
                merchant_id=merchant_id,
                weekday=day,
                opens_at=time(fixture.opens),
                closes_at=time(fixture.closes),
                capacity_per_hour=fixture.capacity,
            )
            for day in fixture.weekdays
        ],
        models.catalogue_items: [
            dict(merchant_id=merchant_id, kind=fixture.kind, **item._asdict())
            for item in fixture.items
        ],
        models.customers: [
            dict(
                merchant_id=merchant_id,
                id=customer_id,
                marketing_consent=rng.random() < 0.8,
                consent_recorded_at=HISTORY_START.astimezone(UTC),
            )
            for customer_id in customer_ids
        ],
        models.transactions: [],
        models.transaction_items: [],
        models.stock_observations: [],
    }

    day_count = (DEMO_END.date() - HISTORY_START.date()).days + 1
    for offset in range(day_count):
        day = HISTORY_START.date() + timedelta(days=offset)
        if day.weekday() not in fixture.weekdays:
            continue
        for hour in range(fixture.opens, fixture.closes):
            count = 1 if hour == fixture.slow_hour else rng.randint(*fixture.orders_per_hour)
            for minute in sorted(rng.sample(range(60), count)):
                occurred_at = datetime.combine(day, time(hour, minute), ZONE)
                if not HISTORY_START <= occurred_at <= DEMO_END:
                    continue
                transaction_id = len(rows[models.transactions]) + 1
                rows[models.transactions].append(
                    dict(
                        merchant_id=merchant_id,
                        id=transaction_id,
                        customer_id=rng.choice(customer_ids),
                        occurred_at=occurred_at.astimezone(UTC),
                    )
                )
                # Plant a recurring cross-sell in each business's purchase history.
                items = fixture.items[:2] if rng.random() < 0.35 else (rng.choice(fixture.items),)
                for number, item in enumerate(items, 1):
                    rows[models.transaction_items].append(
                        dict(
                            merchant_id=merchant_id,
                            transaction_id=transaction_id,
                            line_number=number,
                            item_id=item.id,
                            quantity=1,
                            unit_price_paise=item.price_paise,
                            unit_cost_paise=item.cost_paise,
                        )
                    )

        observed_at = datetime.combine(day, time(16), ZONE)
        if fixture.kind == "product" and HISTORY_START <= observed_at <= DEMO_END:
            for item_id in ("croissant", "bun"):
                rows[models.stock_observations].append(
                    dict(
                        merchant_id=merchant_id,
                        item_id=item_id,
                        observed_at=observed_at.astimezone(UTC),
                        quantity_on_hand=rng.randint(5, 14),
                        sell_by_at=datetime.combine(day, time(fixture.closes), ZONE).astimezone(UTC),
                        merchant_confirmed=True,
                    )
                )
    return rows


def write_rows(connection: Connection, fixture_data: dict) -> None:
    for table, rows in fixture_data.items():
        if rows:
            statement = insert(table).on_conflict_do_nothing(
                index_elements=list(table.primary_key.columns)
            )
            connection.execute(statement, rows)


def write_fixture(connection: Connection, fixture: Fixture) -> None:
    write_rows(connection, fixture_rows(fixture))


def seed_demo(db: Engine) -> None:
    with db.begin() as connection:
        for fixture in FIXTURES:
            write_fixture(connection, fixture)


def main() -> None:
    if not config.DEMO_MODE:
        raise SystemExit("Set DEMO_MODE=true in a demo environment before seeding.")
    seed_demo(engine)
    print("Seeded bakery and salon fixtures. Existing demo clocks were preserved.")


if __name__ == "__main__":
    main()
