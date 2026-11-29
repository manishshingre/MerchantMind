from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError

from merchantmind import config, models
from merchantmind.database import get_engine, metadata
from merchantmind.main import app
from merchantmind.seed import (
    DEMO_END,
    FIXTURES,
    HISTORY_START,
    INITIAL_TIME,
    ZONE,
    fixture_rows,
    main as seed_command,
    seed_demo,
)


BASE = "/api/v1/demo/merchants"


def test_fixture_rows_are_reproducible_and_cover_the_expected_history():
    for fixture in FIXTURES:
        rows = fixture_rows(fixture)
        assert rows == fixture_rows(fixture)
        history = [
            order for order in rows[models.transactions] if order["occurred_at"] <= INITIAL_TIME
        ]
        history_start = INITIAL_TIME - timedelta(days=7) if fixture.id == "dairy-sparse" else HISTORY_START
        assert timedelta(0) <= min(order["occurred_at"] for order in history) - history_start < timedelta(days=1)
        assert INITIAL_TIME - max(order["occurred_at"] for order in history) < timedelta(hours=1)
        for order in rows[models.transactions]:
            local_time = order["occurred_at"].astimezone(ZONE)
            assert local_time.weekday() in fixture.weekdays
            assert fixture.opens <= local_time.hour < fixture.closes
        if fixture.anonymous:
            assert not rows[models.customers]
            assert all(order["customer_id"] is None for order in history)
        else:
            assert {row["marketing_consent"] for row in rows[models.customers]} == {True, False}
        if fixture.id in ("bakery", "dairy"):
            assert any(
                row["merchant_confirmed"] and row["observed_at"] <= INITIAL_TIME < row["sell_by_at"]
                for row in rows[models.stock_observations]
            )
        elif fixture.id == "apparel":
            assert any(
                row["merchant_confirmed"] and row["observed_at"] <= INITIAL_TIME < row["markdown_ends_at"]
                for row in rows[models.stock_observations]
            )
        else:
            assert not rows[models.stock_observations]


def test_demo_mode_disables_routes_and_seed(monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", False)
    with TestClient(app) as client:
        assert client.get(BASE).status_code == 404

    with pytest.raises(SystemExit, match="DEMO_MODE=true"):
        seed_command()


def database_counts(db):
    with db.connect() as connection:
        return [
            connection.scalar(select(func.count()).select_from(table))
            for table in metadata.sorted_tables
        ]


def test_merchant_clock_advances_without_duplicates(seeded_database, monkeypatch):
    db = seeded_database
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: db)
    counts = database_counts(db)
    after = {"after": INITIAL_TIME.isoformat(), "limit": 200}
    target = {"as_of": (INITIAL_TIME + timedelta(days=1)).isoformat()}
    with TestClient(app) as client:
        assert {row["id"] for row in client.get(BASE).json()} == {
            "bakery", "salon", "cafe", "restaurant", "dairy", "dairy-sparse", "kirana", "apparel", "bakery-switchback",
        }
        assert client.get(f"{BASE}/unknown/clock").status_code == 404
        bakery = f"{BASE}/bakery"
        salon = f"{BASE}/salon"
        salon_clock = client.get(f"{salon}/clock").json()
        assert client.get(f"{bakery}/transactions", params=after).json() == []
        stock_before = client.get(f"{bakery}/stock-observations").json()
        assert stock_before
        assert client.get(f"{salon}/stock-observations").json() == []

        with ThreadPoolExecutor(max_workers=2) as executor:
            responses = list(executor.map(
                lambda _: client.post(f"{bakery}/clock/advance", json=target), range(2)
            ))
        assert [response.status_code for response in responses] == [200, 200]
        assert responses[0].json() == responses[1].json()

        events = client.get(f"{bakery}/transactions", params=after).json()
        assert events and len({event["id"] for event in events}) == len(events)
        assert all(event["items"] for event in events)
        assert {item["item_id"] for event in events for item in event["items"]} <= {
            item.id for item in FIXTURES[0].items
        }
        assert len(client.get(f"{bakery}/stock-observations").json()) > len(stock_before)
        assert client.get(f"{salon}/transactions", params=after).json() == []
        assert client.get(f"{salon}/clock").json() == salon_clock
        assert client.post(
            f"{bakery}/clock/advance", json={"as_of": INITIAL_TIME.isoformat()}
        ).status_code == 409
        assert client.post(
            f"{bakery}/clock/advance", json={"as_of": (DEMO_END + timedelta(days=1)).isoformat()}
        ).status_code == 422

        salon_target = {"as_of": (INITIAL_TIME + timedelta(days=2)).isoformat()}
        assert client.post(f"{salon}/clock/advance", json=salon_target).status_code == 200
        salon_events = client.get(f"{salon}/transactions", params=after).json()
        assert salon_events
        assert {item["item_id"] for event in salon_events for item in event["items"]} <= {
            item.id for item in FIXTURES[1].items
        }

        seed_demo(db)
        assert database_counts(db) == counts
        assert client.get(f"{bakery}/clock").json() == responses[0].json()
        assert client.get(f"{bakery}/transactions", params=after).json() == events


def test_database_rejects_transaction_line_for_another_merchant(seeded_database):
    with pytest.raises(IntegrityError), seeded_database.begin() as connection:
        connection.execute(insert(models.transaction_items).values(
            merchant_id="bakery",
            transaction_id=1,
            line_number=99,
            item_id="haircut",
            quantity=1,
            unit_price_paise=100,
            unit_cost_paise=50,
        ))
