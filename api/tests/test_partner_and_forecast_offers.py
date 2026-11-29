from datetime import datetime, timedelta
import os

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.demand_forecast import DemandForecast, HourForecast
from merchantmind.main import app
from merchantmind.realistic_demo import REALISTIC_FIXTURES, install_realistic, realistic_rows
from merchantmind.seed import INITIAL_TIME


def test_realistic_fixtures_are_repeatable_and_preserve_original_merchants(seeded_database):
    fixture = REALISTIC_FIXTURES[0]
    data = realistic_rows(fixture)
    assert data == realistic_rows(fixture)
    orders = data[models.transactions]
    assert min(item["occurred_at"] for item in orders) < INITIAL_TIME - timedelta(weeks=25)
    assert len({item["customer_id"] for item in orders}) > 100
    assert len({item["occurred_at"].hour for item in orders}) > 5
    install_realistic(seeded_database)
    install_realistic(seeded_database)
    with seeded_database.connect() as connection:
        ids = set(connection.scalars(select(models.merchants.c.id)))
    assert {"bakery", "salon", "bakery-realistic", "salon-realistic"} <= ids


def test_offer_generation_uses_forecast_and_partner_reports_grounded_offer(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    quiet = INITIAL_TIME + timedelta(hours=18)  # noon next day in IST
    prediction = DemandForecast(history_hours=1344, hours=[
        HourForecast(starts_at=quiet.isoformat(), orders=1, p10=.4, p90=2),
        HourForecast(starts_at=(quiet + timedelta(hours=1)).isoformat(), orders=4, p10=3, p90=5),
        HourForecast(starts_at=(INITIAL_TIME + timedelta(hours=5)).isoformat(), orders=0, p10=0, p90=0),
    ])
    monkeypatch.setattr("merchantmind.growth_workflow.get_demand_forecast", lambda *args: prediction)
    with TestClient(app) as client:
        profile = client.get("/api/v1/merchants/bakery/profile").json()
        profile["description"] = "A small bakery"
        profile = client.put("/api/v1/merchants/bakery/profile", json=profile).json()
        assert client.post("/api/v1/merchants/bakery/profile/category-confirmation", json={
            "version": profile["version"], "taxonomy_version": config.TAXONOMY_VERSION, "category_id": "bakery"}).status_code == 200
        inbox = client.post("/api/v1/merchants/bakery/recommendations/generate").json()
        card = next(item for item in inbox["recommendations"] if item["candidate"]["strategy"] != "clearance")
        assert datetime.fromisoformat(card["candidate"]["starts_at"]) == quiet
        assert card["candidate"]["assumptions"]["expected_slot_orders"] == 2
        assert any(item["source"] == "timesfm" for item in card["candidate"]["evidence"])
        response = client.post("/api/v1/merchants/bakery/partner", json={"question": "What offer should I try?"})
        assert response.status_code == 200
        assert inbox["recommendations"][0]["candidate"]["title"] in response.json()["answer"]
        action = client.post("/api/v1/merchants/bakery/partner", json={"question": "Approve and send it"}).json()
        assert "cannot approve" in action["answer"]


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_TIMESFM") != "1", reason="Opt in to real TimesFM inference")
def test_live_timesfm_forecast_drives_offers(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        profile = client.get("/api/v1/merchants/bakery/profile").json()
        profile["description"] = "A bakery"
        profile = client.put("/api/v1/merchants/bakery/profile", json=profile).json()
        confirmation = client.post("/api/v1/merchants/bakery/profile/category-confirmation", json={
            "version": profile["version"], "taxonomy_version": config.TAXONOMY_VERSION, "category_id": "bakery"})
        assert confirmation.status_code == 200
        forecast = client.get("/api/v1/merchants/bakery/demand-forecast")
        assert forecast.status_code == 200, forecast.text
        assert len(forecast.json()["hours"]) == 24
        inbox = client.post("/api/v1/merchants/bakery/recommendations/generate")
        assert inbox.status_code == 200, inbox.text
        assert any(evidence["source"] == "timesfm" for item in inbox.json()["recommendations"]
                   for evidence in item["candidate"]["evidence"]), " | ".join(inbox.json()["blocked"])
