import os
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import insert, select

from merchantmind import config, models
from merchantmind.classification import CategoryUnavailable, get_classifier
from merchantmind.database import get_engine
from merchantmind.main import app
from merchantmind.seed import FIXTURES, write_fixture


BAKERY = "We bake sourdough loaves, butter croissants and cakes fresh every morning."
BARBER = "I run a neighborhood barber serving men's haircuts, beard trims, and hot towel shaves."
CAFE = "We run a café serving espresso, cappuccinos, sandwiches and pastries for sit-in and takeaway."
VAGUE = "We serve local customers six days a week."


class FakeClassifier:
    def suggest(self, description, categories):
        assert {item.id for item in categories if item.selectable} >= {"bakery", "barbershop", "salon"}
        if description == "Provider outage":
            raise CategoryUnavailable
        if description == "Unexpected result":
            return "personal-care"
        return {BAKERY: "bakery", BARBER: "barbershop", CAFE: "cafe"}.get(description)


def make_client(db, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: db)
    return TestClient(app)


def save_description(client, path, description):
    initial = client.get(path).json()
    initial["description"] = description
    result = client.put(path, json=initial)
    assert result.status_code == 200, result.text
    return result.json()


@pytest.mark.parametrize(
    ("merchant", "description", "category"),
    [("bakery", BAKERY, "bakery"), ("salon", BARBER, "barbershop"), ("bakery", CAFE, "cafe")],
)
def test_suggestions_require_confirmation(seeded_database, monkeypatch, merchant, description, category):
    monkeypatch.setitem(app.dependency_overrides, get_classifier, FakeClassifier)
    path = f"/api/v1/merchants/{merchant}/profile"
    with make_client(seeded_database, monkeypatch) as client:
        taxonomy = client.get("/api/v1/taxonomy").json()
        assert taxonomy["version"] == "2"
        assert {item["id"] for item in taxonomy["categories"] if item["selectable"]} == {
            "bakery", "barbershop", "salon", "other", "cafe", "restaurant", "dairy", "kirana", "apparel",
        }
        draft = save_description(client, path, description)
        assert draft["version"] == 1
        assert draft["category_id"] is None
        result = client.post(f"{path}/category-suggestion", json={"version": draft["version"]})
        assert result.status_code == 200, result.text
        assert result.json() == {
            "profile_version": 1, "taxonomy_version": taxonomy["version"], "category_id": category
        }
        assert client.get(path).json()["category_id"] is None
        category_choice = {"version": 1, "taxonomy_version": taxonomy["version"], "category_id": category}
        stale_choice = {**category_choice, "taxonomy_version": "1"}
        assert client.post(f"{path}/category-confirmation", json=stale_choice).status_code == 409
        response = client.post(f"{path}/category-confirmation", json=category_choice)
        assert response.status_code == 200, response.text
        assert client.get(path).json() == response.json()
        assert response.json()["version"] == 2
        assert response.json()["category_id"] == category
        assert client.put(path, json=draft).status_code == 409
        revised = save_description(client, path, VAGUE)
        assert revised["category_id"] is None


@pytest.mark.parametrize(("description", "provider_status", "selected_category"), [
    (VAGUE, 200, "other"), ("Provider outage", 503, "cafe"), ("Unexpected result", 503, "salon"),
])
def test_manual_category_selection_preserves_draft(
    seeded_database, monkeypatch, description, provider_status, selected_category,
):
    monkeypatch.setitem(app.dependency_overrides, get_classifier, FakeClassifier)
    path = "/api/v1/merchants/salon/profile"
    with make_client(seeded_database, monkeypatch) as client:
        draft = save_description(client, path, description)
        result = client.post(f"{path}/category-suggestion", json={"version": draft["version"]})
        assert result.status_code == provider_status, result.text
        if provider_status == 200:
            assert result.json()["category_id"] is None
        assert client.get(path).json() == draft

        taxonomy = client.get("/api/v1/taxonomy").json()
        choice = {"version": draft["version"], "taxonomy_version": taxonomy["version"], "category_id": "retail"}
        assert client.post(f"{path}/category-confirmation", json=choice).status_code == 422
        choice["category_id"] = selected_category
        response = client.post(f"{path}/category-confirmation", json=choice)
        assert response.status_code == 200, response.text
        assert response.json()["category_id"] == selected_category
        assert response.json()["description"] == draft["description"]


def test_upgrade_preserves_confirmed_profiles_cached_research_and_perishable_stock(empty_database, monkeypatch):
    alembic = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    stock = models.stock_observations
    perishable_stock = select(stock.c.observed_at, stock.c.sell_by_at, stock.c.quantity_on_hand).where(
        stock.c.merchant_id == "bakery", stock.c.item_id == "croissant",
    ).order_by(stock.c.observed_at)
    with empty_database.begin() as connection:
        alembic.attributes["connection"] = connection
        command.upgrade(alembic, "0005")
        for fixture in FIXTURES:
            if fixture.id in ("bakery", "salon"):
                write_fixture(connection, fixture._replace(waste_item_id=None))
        legacy_stock = connection.execute(perishable_stock).all()
        assert legacy_stock

    with make_client(empty_database, monkeypatch) as client:
        profiles = {}
        monkeypatch.setattr(config, "TAXONOMY_VERSION", "1")
        for merchant, description, category in [("bakery", BAKERY, "bakery"), ("salon", BARBER, "barbershop")]:
            path = f"/api/v1/merchants/{merchant}/profile"
            draft = save_description(client, path, description)
            result = client.post(f"{path}/category-confirmation", json={
                "version": draft["version"], "taxonomy_version": "1", "category_id": category,
            })
            assert result.status_code == 200, result.text
            profiles[merchant] = result.json()
        with empty_database.begin() as connection:
            connection.execute(insert(models.research_cache).values(
                taxonomy_version="1", category_id="bakery", objective=profiles["bakery"]["objective"],
                provider="stage-1-test", retrieved_at=datetime.now(UTC), strategies=[],
            ))
            alembic.attributes["connection"] = connection
            command.upgrade(alembic, "head")
            assert connection.execute(perishable_stock).all() == legacy_stock

        monkeypatch.setattr(config, "TAXONOMY_VERSION", "2")
        assert client.get("/api/v1/taxonomy").json()["version"] == "2"
        for merchant, saved in profiles.items():
            path = f"/api/v1/merchants/{merchant}/profile"
            assert client.get(path).json() == saved
            result = client.post(f"{path}/category-confirmation", json={
                "version": saved["version"], "taxonomy_version": "2", "category_id": saved["category_id"],
            })
            assert result.status_code == 200, result.text
            assert result.json() == saved
        research = client.get("/api/v1/merchants/bakery/research").json()
        assert research["provenance"] == "cached"
        assert research["provider"] == "stage-1-test"

        result = client.post("/api/v1/merchants/bakery/profile/category-confirmation", json={
            "version": profiles["bakery"]["version"], "taxonomy_version": "2", "category_id": "cafe",
        })
        assert result.status_code == 200, result.text
        assert result.json()["taxonomy_version"] == "2"
        assert result.json()["category_id"] == "cafe"
        assert result.json()["version"] == profiles["bakery"]["version"] + 1


def test_editing_profile_updates_current_data_and_keeps_history(seeded_database, monkeypatch):
    path = "/api/v1/merchants/bakery/profile"
    with make_client(seeded_database, monkeypatch) as client:
        salon_before = client.get("/api/v1/merchants/salon/profile").json()
        first = save_description(client, path, BAKERY)
        edit = deepcopy(first)
        edit["objective"] = "basket_value"
        edit["guardrails"]["budget_paise"] = 12_345
        edit["operating_hours"][0]["opens_at"] = "09:00"
        edit["catalogue"][0]["price_paise"] += 1
        edit["catalogue"].append({
            "id": "muffin", "name": "Muffin", "kind": "product", "price_paise": 9_000, "cost_paise": 4_000
        })
        response = client.put(path, json=edit)
        assert response.status_code == 200, response.text
        assert response.json()["version"] == 2
        assert client.get("/api/v1/merchants/salon/profile").json() == salon_before
        assert client.get("/api/v1/merchants/bakery/guardrails").json()["budget_paise"] == 12_345
        assert client.get("/api/v1/merchants/unknown/profile").status_code == 404

        items, hours, limits = models.catalogue_items, models.operating_hours, models.guardrail_versions
        with seeded_database.connect() as connection:
            assert connection.scalar(select(items.c.cost_paise).where(
                items.c.merchant_id == "bakery", items.c.id == "muffin"
            )) == 4_000
            assert connection.scalar(select(hours.c.opens_at).where(
                hours.c.merchant_id == "bakery", hours.c.weekday == 0
            )).isoformat() == "09:00:00"
            assert list(connection.scalars(select(limits.c.budget_paise).where(
                limits.c.merchant_id == "bakery"
            ).order_by(limits.c.version))) == [50_000, 12_345]


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_CLASSIFICATION") != "1", reason="Live OpenAI classification smoke test")
def test_live_openai_classification(seeded_database, monkeypatch):
    assert os.getenv("OPENAI_API_KEY"), "Configure OPENAI_API_KEY in the API environment"
    with make_client(seeded_database, monkeypatch) as client:
        for merchant, description, expected in [
            ("bakery", BAKERY, "bakery"), ("salon", BARBER, "barbershop"), ("bakery", CAFE, "cafe"),
            ("bakery", "We run a small business and serve local customers.", None),
        ]:
            path = f"/api/v1/merchants/{merchant}/profile"
            draft = save_description(client, path, description)
            response = client.post(f"{path}/category-suggestion", json={"version": draft["version"]})
            assert response.status_code == 200, response.text
            assert response.json()["category_id"] == expected
