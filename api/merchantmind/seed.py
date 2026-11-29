"""Install the deterministic merchant demo fixtures."""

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
APPAREL_MARKDOWN_END = INITIAL_TIME + timedelta(days=3)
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
    stock_item_ids: tuple[str, ...] = ()
    stock_sell_by: time | None = None
    stock_units: int | None = None
    history_days: int = 56
    markdown_ends_at: datetime | None = None
    waste_item_id: str | None = None
    anonymous: bool = False


DAIRY_MENU = (
    Item("milk", "Fresh milk (1 L)", 8000, 3400),
    Item("curd", "Fresh curd cup", 9500, 3200),
    Item("paneer", "Fresh paneer", 17000, 7900),
    Item("lassi", "Sweet lassi", 7500, 2900),
)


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
        15, (3, 6), ("croissant", "bun"), waste_item_id="croissant",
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
    Fixture(
        "cafe", "Afternoon Cup Café", "product", range(7), 9, 20, 20,
        (
            Item("sandwich", "Grilled sandwich", 16000, 6200),
            Item("espresso", "Espresso", 9000, 2300),
            Item("iced-tea", "Iced tea", 11000, 3000),
            Item("banana-bread", "Banana bread", 8500, 3400),
        ),
        15, (4, 8),
    ),
    Fixture(
        "restaurant", "Neighbourhood Kitchen", "product", range(7), 11, 20, 24,
        (
            Item("paneer-wrap", "Paneer wrap", 18500, 6900),
            Item("lime-soda", "Fresh lime soda", 7000, 1800),
            Item("rice-bowl", "Vegetable rice bowl", 20000, 7700),
            Item("soup", "Tomato soup", 11000, 3900),
        ),
        16, (6, 12),
    ),
    Fixture(
        "dairy", "Daily Milk Dairy", "product", range(7), 9, 20, 26,
        DAIRY_MENU, 15, (4, 7), ("curd",), stock_sell_by=time(18, 50), stock_units=12, waste_item_id="curd",
    ),
    Fixture(
        "dairy-sparse", "New Day Dairy", "product", range(7), 9, 20, 16,
        DAIRY_MENU, 15, (1, 2), history_days=7,
    ),
    Fixture(
        "kirana", "Corner Kirana", "product", range(7), 9, 20, 24,
        (
            Item("rice", "Rice (1 kg)", 15000, 6500),
            Item("dal", "Toor dal (500 g)", 9500, 3800),
            Item("atta", "Wheat atta (1 kg)", 12000, 5800),
            Item("cumin", "Cumin (100 g)", 7000, 2800),
        ),
        15, (4, 8),
    ),
    Fixture(
        "apparel", "Market Lane Apparel", "product", range(7), 10, 20, 24,
        (
            Item("shirt", "Cotton shirt", 25000, 10000),
            Item("belt", "Woven belt", 12000, 4500),
            Item("winter-jacket", "Winter jacket", 45000, 20000),
            Item("scarf", "Knit scarf", 17000, 7000),
        ),
        15, (4, 8), ("winter-jacket",), stock_units=12, markdown_ends_at=APPAREL_MARKDOWN_END,
    ),
)
FIXTURES += (FIXTURES[0]._replace(
    id="bakery-switchback", name="Walk-In Bakery", stock_item_ids=(), waste_item_id=None,
    anonymous=True, capacity=24,
),)


def fixture_rows(fixture: Fixture) -> dict:
    merchant_id = fixture.id
    rng = Random(f"{FIXTURE_SEED}:{merchant_id}")
    history_start = INITIAL_TIME - timedelta(days=fixture.history_days)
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
                consent_recorded_at=history_start.astimezone(UTC),
            )
            for customer_id in customer_ids if not fixture.anonymous
        ],
        models.transactions: [],
        models.transaction_items: [],
        models.stock_observations: [],
        models.recorded_waste: [],
    }

    day_count = (DEMO_END.date() - history_start.date()).days + 1
    for offset in range(day_count):
        day = history_start.date() + timedelta(days=offset)
        if day.weekday() not in fixture.weekdays:
            continue
        for hour in range(fixture.opens, fixture.closes):
            count = 1 if hour == fixture.slow_hour else rng.randint(*fixture.orders_per_hour)
            for minute in sorted(rng.sample(range(60), count)):
                occurred_at = datetime.combine(day, time(hour, minute), ZONE)
                if not history_start <= occurred_at <= DEMO_END:
                    continue
                transaction_id = len(rows[models.transactions]) + 1
                rows[models.transactions].append(
                    dict(
                        merchant_id=merchant_id,
                        id=transaction_id,
                        customer_id=None if fixture.anonymous else rng.choice(customer_ids),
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

        if fixture.waste_item_id and offset % 7 == 3:
            observed_waste = datetime.combine(day, time(17), ZONE)
            if history_start <= observed_waste <= DEMO_END:
                rows[models.recorded_waste].append(dict(
                    merchant_id=merchant_id, item_id=fixture.waste_item_id,
                    observed_at=observed_waste.astimezone(UTC), quantity=1 + (offset // 7) % 3,
                ))
        observed_at = datetime.combine(day, time(16), ZONE)
        if not fixture.stock_item_ids or not history_start <= observed_at <= DEMO_END:
            continue
        if fixture.markdown_ends_at is not None:
            if day < INITIAL_TIME.date() or observed_at >= fixture.markdown_ends_at:
                continue
            deadline = {"markdown_ends_at": fixture.markdown_ends_at.astimezone(UTC)}
        else:
            sell_by = datetime.combine(day, fixture.stock_sell_by or time(fixture.closes), ZONE)
            deadline = {"sell_by_at": sell_by.astimezone(UTC)}
        for item_id in fixture.stock_item_ids:
            rows[models.stock_observations].append(
                dict(
                    merchant_id=merchant_id,
                    item_id=item_id,
                    observed_at=observed_at.astimezone(UTC),
                    quantity_on_hand=fixture.stock_units if fixture.stock_units is not None else rng.randint(5, 14),
                    merchant_confirmed=True,
                    **deadline,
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
    print("Seeded the merchant fixtures, including the anonymous-order switchback demo. Existing demo clocks were preserved.")


if __name__ == "__main__":
    main()
