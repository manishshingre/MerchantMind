from datetime import timedelta

from fastapi.testclient import TestClient

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.insights import Order, customer_segments, hourly_summary
from merchantmind.main import app
from merchantmind.profile_schemas import BusinessProfile, OperatingHours
from merchantmind.seed import FIXTURES, HISTORY_START, INITIAL_TIME, fixture_rows


def test_insights_match_seeded_transactions_and_follow_the_merchant_clock(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    planted = {
        "bakery": ({"croissant", "coffee"}, 15),
        "bakery-switchback": ({"croissant", "coffee"}, 15),
        "salon": ({"haircut", "beard-trim"}, 14),
        "cafe": ({"sandwich", "espresso"}, 15),
        "restaurant": ({"paneer-wrap", "lime-soda"}, 16),
        "dairy": ({"milk", "curd"}, 15),
        "kirana": ({"rice", "dal"}, 15),
        "apparel": ({"shirt", "belt"}, 15),
    }

    with TestClient(app) as client:
        initial = {}
        for fixture in FIXTURES:
            response = client.get(f"/api/v1/merchants/{fixture.id}/insights")
            assert response.status_code == 200, response.text
            report = initial[fixture.id] = response.json()
            if fixture.id != "dairy-sparse":
                pair, slow_hour = planted[fixture.id]
                baseline = report["slow_slots"][0]
                assert baseline["hour"] == slow_hour
                assert baseline["orders_per_open_hour"] == 1
                assert baseline["order_count"] == baseline["open_hours"] > 0
                affinity = report["item_affinities"][0]
                assert set(affinity["item_ids"]) == pair
                assert affinity["together_orders"] > 5
                assert affinity["lift"] > 1
            assert report["source"] == "synthetic_demo"

            rows = fixture_rows(fixture)
            eligible = {row["id"] for row in rows[models.transactions]
                        if HISTORY_START < row["occurred_at"] <= INITIAL_TIME}
            sales = sum(line["quantity"] * line["unit_price_paise"]
                        for line in rows[models.transaction_items] if line["transaction_id"] in eligible)
            assert report["order_count"] == len(eligible)
            assert report["sales_paise"] == sales
            assert abs(report["average_basket_paise"] - sales / len(eligible)) <= 0.5

        advanced = INITIAL_TIME + timedelta(days=1)
        response = client.post("/api/v1/demo/merchants/bakery/clock/advance", json={"as_of": advanced.isoformat()})
        assert response.status_code == 200
        updated = client.get("/api/v1/merchants/bakery/insights").json()
        assert updated["as_of"] == response.json()["as_of"]
        assert updated["period_start"] != initial["bakery"]["period_start"]
        assert client.get("/api/v1/merchants/salon/insights").json() == initial["salon"]


def test_partial_hours_are_prorated_and_empty_order_slots_are_included():
    start = INITIAL_TIME.replace(hour=8, minute=0)
    end = start.replace(hour=11, minute=15)
    hours = OperatingHours.model_validate({
        "weekday": start.weekday(), "opens_at": "08:30", "closes_at": "11:30", "capacity_per_hour": 10,
    })
    profile = BusinessProfile.model_construct(timezone="Asia/Kolkata", operating_hours=[hours])
    orders = [
        Order(start.replace(hour=8, minute=15), "before_open"),
        Order(start.replace(hour=8, minute=45), "buyer"),
        Order(end, "at_cutoff"),
    ]
    baselines, typical, slow = hourly_summary(profile, start, end, orders)
    assert [(row.hour, row.open_hours, row.order_count) for row in baselines] == [
        (8, 0.5, 1), (9, 1, 0), (10, 1, 0), (11, 0.25, 0),
    ]
    assert typical is None
    assert slow == []


def test_customer_segments_are_exclusive_with_opt_in_counts():
    orders = [
        Order(INITIAL_TIME, "repeat"),
        Order(INITIAL_TIME - timedelta(days=30), "repeat"),
        Order(INITIAL_TIME - timedelta(days=1), "once"),
        Order(INITIAL_TIME - timedelta(days=28), "lapsed"),
    ]
    segments = customer_segments(orders, INITIAL_TIME, {"repeat", "lapsed", "no_orders"})
    assert {row.segment: (row.customer_count, row.opted_in_count) for row in segments} == {
        "recent_repeat": (1, 1), "recent_first_time": (1, 0), "lapsed": (1, 1),
    }
