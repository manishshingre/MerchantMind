import os
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from merchantmind import config, models
from merchantmind.classification import CategoryUnavailable, get_classifier
from merchantmind.database import get_engine
from merchantmind.main import app


BAKERY = "We bake sourdough loaves, butter croissants and cakes fresh every morning."
BARBER = "I run a neighborhood barber serving men's haircuts, beard trims, and hot towel shaves."
VAGUE = "We serve local customers six days a week."


class FakeClassifier:
    def suggest(self, description, categories):
        assert {item.id for item in categories if item.selectable} >= {"bakery", "barbershop", "salon"}
        if description == "Provider outage":
            raise CategoryUnavailable
        if description == "Unexpected result":
            return "personal-care"
        return {BAKERY: "bakery", BARBER: "barbershop"}.get(description)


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
    [("bakery", BAKERY, "bakery"), ("salon", BARBER, "barbershop")],
)
def test_suggestions_require_confirmation(seeded_database, monkeypatch, merchant, description, category):
    monkeypatch.setitem(app.dependency_overrides, get_classifier, FakeClassifier)
    path = f"/api/v1/merchants/{merchant}/profile"
    with make_client(seeded_database, monkeypatch) as client:
        taxonomy = client.get("/api/v1/taxonomy").json()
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
        response = client.post(f"{path}/category-confirmation", json=category_choice)
        assert response.status_code == 200, response.text
        assert client.get(path).json() == response.json()
        assert response.json()["version"] == 2
        assert response.json()["category_id"] == category
        assert client.put(path, json=draft).status_code == 409
        revised = save_description(client, path, VAGUE)
        assert revised["category_id"] is None


@pytest.mark.parametrize(("description", "provider_status"), [(VAGUE, 200), ("Provider outage", 503), ("Unexpected result", 503)])
def test_manual_category_selection_preserves_draft(seeded_database, monkeypatch, description, provider_status):
    monkeypatch.setitem(app.dependency_overrides, get_classifier, FakeClassifier)
    path = "/api/v1/merchants/salon/profile"
    with make_client(seeded_database, monkeypatch) as client:
        draft = save_description(client, path, description)
        result = client.post(f"{path}/category-suggestion", json={"version": draft["version"]})
        assert result.status_code == provider_status, result.text
        if provider_status == 200:
            assert result.json()["category_id"] is None
        assert client.get(path).json() == draft

        choice = {"version": draft["version"], "taxonomy_version": "1", "category_id": "personal-care"}
        assert client.post(f"{path}/category-confirmation", json=choice).status_code == 422
        choice["category_id"] = "salon"
        response = client.post(f"{path}/category-confirmation", json=choice)
        assert response.status_code == 200, response.text
        assert response.json()["category_id"] == "salon"
        assert response.json()["description"] == draft["description"]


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


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_CLASSIFICATION") != "1", reason="Live OpenAI smoke test")
def test_live_openai_classification(seeded_database, monkeypatch):
    assert os.getenv("OPENAI_API_KEY"), "Configure OPENAI_API_KEY in the API environment"
    with make_client(seeded_database, monkeypatch) as client:
        for merchant, description, expected in [("bakery", BAKERY, "bakery"), ("salon", BARBER, "barbershop")]:
            path = f"/api/v1/merchants/{merchant}/profile"
            draft = save_description(client, path, description)
            response = client.post(f"{path}/category-suggestion", json={"version": draft["version"]})
            assert response.status_code == 200, response.text
            assert response.json()["category_id"] == expected
