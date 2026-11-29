"""Reproducible, illustrative merchants with richer seasonality than the Stage 1 fixtures.

The distributions are designed assumptions, not estimates fitted to real merchants.
The generated merchants use separate IDs so installing them never replaces existing data.
"""
import csv
import math
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from random import Random

from sqlalchemy.engine import Engine

from . import config, models
from .database import engine
from .seed import DEMO_END, FIXTURES, INITIAL_TIME, ZONE, fixture_rows, write_rows

REALISTIC_FIXTURES = tuple(fixture._replace(id=fixture.id + "-realistic", name=fixture.name + " · seasonal demo")
                           for fixture in FIXTURES[:2])
START = INITIAL_TIME - timedelta(weeks=26)


def poisson(rng: Random, rate: float) -> int:
    threshold, product, count = math.exp(-rate), 1.0, 0
    while product > threshold:
        product *= rng.random()
        count += 1
    return count - 1


def realistic_rows(fixture):
    rng = Random(f"merchantmind-seasonal-v1:{fixture.id}")
    rows = fixture_rows(fixture)
    rows[models.transactions] = []
    rows[models.transaction_items] = []
    rows[models.stock_observations] = []
    rows[models.recorded_waste] = []
    customer_ids = [f"customer-{number:03}" for number in range(1, 241)]
    weights = [rng.lognormvariate(0, .8) * (0.08 if i % 7 == 0 else 1) for i in range(len(customer_ids))]
    rows[models.customers] = [dict(merchant_id=fixture.id, id=customer,
                                  marketing_consent=rng.random() < .78,
                                  consent_recorded_at=START.astimezone(UTC)) for customer in customer_ids]
    days = (DEMO_END.date() - START.date()).days + 1
    for offset in range(days):
        day = START.date() + timedelta(days=offset)
        if day.weekday() not in fixture.weekdays:
            continue
        weekend = (1.23 if fixture.kind == "product" else 1.32) if day.weekday() >= 5 else 1.0
        payday = 1.12 if day.day <= 3 or day.day >= 29 else 1.0
        seasonal = 1 + .09 * math.sin(2 * math.pi * offset / 90)
        daily = rng.lognormvariate(-.025, .18)
        for hour in range(fixture.opens, fixture.closes):
            if fixture.kind == "product":
                hourly = {8: 4.8, 9: 6.0, 10: 5.5, 11: 4.7, 12: 4.3, 13: 4.0, 14: 3.0,
                          15: 1.15, 16: 3.3, 17: 5.2, 18: 6.0, 19: 4.4}[hour]
            else:
                hourly = {10: 2.0, 11: 2.5, 12: 2.9, 13: 2.1, 14: .65, 15: 1.6,
                          16: 2.5, 17: 3.2, 18: 3.4, 19: 2.4}[hour]
            count = min(fixture.capacity, poisson(rng, hourly * weekend * payday * seasonal * daily))
            for minute in sorted(rng.randrange(60) for _ in range(count)):
                occurred = datetime.combine(day, time(hour, minute), ZONE)
                if not START <= occurred <= DEMO_END:
                    continue
                # A minority have become inactive by the final month.
                active_weights = [weight * (.02 if i % 7 == 0 and occurred >= INITIAL_TIME - timedelta(days=35) else 1)
                                  for i, weight in enumerate(weights)]
                customer = rng.choices(customer_ids, weights=active_weights, k=1)[0]
                order_id = len(rows[models.transactions]) + 1
                rows[models.transactions].append(dict(merchant_id=fixture.id, id=order_id, customer_id=customer,
                                                       occurred_at=occurred.astimezone(UTC)))
                if rng.random() < (.32 if fixture.kind == "product" else .28):
                    items = fixture.items[:2]
                else:
                    items = (rng.choices(fixture.items, weights=([5, 4, 2, 3, 2] if fixture.kind == "product"
                                                                  else [6, 3, 2, 2]), k=1)[0],)
                for number, item in enumerate(items, 1):
                    rows[models.transaction_items].append(dict(merchant_id=fixture.id, transaction_id=order_id,
                        line_number=number, item_id=item.id, quantity=1, unit_price_paise=item.price_paise,
                        unit_cost_paise=item.cost_paise))
        if fixture.kind == "product":
            observed = datetime.combine(day, time(16), ZONE)
            if START <= observed <= DEMO_END:
                for item_id in ("croissant", "bun"):
                    rows[models.stock_observations].append(dict(merchant_id=fixture.id, item_id=item_id,
                        observed_at=observed.astimezone(UTC), quantity_on_hand=rng.randint(3, 14),
                        sell_by_at=datetime.combine(day, time(fixture.closes), ZONE).astimezone(UTC),
                        merchant_confirmed=True))
    return rows


def install_realistic(db: Engine):
    with db.begin() as connection:
        for fixture in REALISTIC_FIXTURES:
            write_rows(connection, realistic_rows(fixture))


def export_csv(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    for fixture in REALISTIC_FIXTURES:
        for table, rows in realistic_rows(fixture).items():
            if rows:
                with (output / f"{fixture.id}_{table.name}.csv").open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)


def main():
    if not config.DEMO_MODE:
        raise SystemExit("Set DEMO_MODE=true before installing demo data.")
    import sys
    if len(sys.argv) == 3 and sys.argv[1] == "export":
        export_csv(Path(sys.argv[2]))
    else:
        install_realistic(engine)
        print("Installed seasonal demo merchants; existing rows were preserved.")


if __name__ == "__main__":
    main()
