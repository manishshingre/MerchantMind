import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from openai import OpenAI
from sqlalchemy import update

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.main import app
from merchantmind.research_provider import (
    OpenAIResearchProvider,
    ResearchContext,
    ResearchUnavailable,
    Strategy,
    get_research_provider,
)


SOURCE = "https://example.test/pastry-guide"


class FakeResearch:
    name = "fake-search"

    def __init__(self):
        self.calls = []
        self.unavailable = False

    def search(self, context):
        self.calls.append(context)
        if self.unavailable:
            raise ResearchUnavailable
        return [Strategy(
            kind="bundle", title="Pair a pastry with a drink", summary="Try a complementary bundle.",
            source_title="Test pastry guide", source_url=SOURCE,
        )]


def confirm_profile(client, merchant, category, objective="basket_value"):
    profile_path = f"/api/v1/merchants/{merchant}/profile"
    draft = client.get(profile_path).json()
    draft.update(description=f"Demo description for {merchant}", objective=objective)
    saved = client.put(profile_path, json=draft)
    assert saved.status_code == 200, saved.text
    confirmed = client.post(f"{profile_path}/category-confirmation", json={
        "version": saved.json()["version"], "taxonomy_version": "1", "category_id": category,
    })
    assert confirmed.status_code == 200, confirmed.text


def test_research_shares_only_category_and_objective_cache_with_clear_fallback(seeded_database, monkeypatch):
    fake = FakeResearch()
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    monkeypatch.setitem(app.dependency_overrides, get_research_provider, lambda: fake)
    bakery = "/api/v1/merchants/bakery/research"
    salon = "/api/v1/merchants/salon/research"
    with TestClient(app) as client:
        assert client.get(bakery).json()["status"] == "category_required"
        confirm_profile(client, "bakery", "bakery")
        initial = client.get(bakery).json()
        assert initial["status"] == "not_searched"
        assert initial["provenance"] == "curated"
        assert initial["strategies"][0]["source_title"] == "MerchantMind Stage 1 curated playbook"
        assert initial["strategies"][0]["source_url"] is None
        assert fake.calls == []

        live = client.post(f"{bakery}/refresh", json={}).json()
        assert live["status"] == "ready"
        assert live["provenance"] == "live"
        assert live["provider"] == fake.name
        assert live["strategies"][0]["source_url"] == SOURCE
        assert abs(datetime.now(UTC) - datetime.fromisoformat(live["retrieved_at"])) < timedelta(seconds=10)
        assert fake.calls == [ResearchContext("1", "bakery", "Bakery", "basket_value")]

        confirm_profile(client, "salon", "bakery")
        cached = client.post(f"{salon}/refresh", json={}).json()
        assert cached["provenance"] == "cached"
        assert cached["retrieved_at"] == live["retrieved_at"]
        assert len(fake.calls) == 1

        fake.unavailable = True
        cached = client.post(f"{bakery}/refresh", json={"force": True}).json()
        assert cached["status"] == "provider_unavailable"
        assert cached["provenance"] == "cached"
        assert cached["strategies"] == live["strategies"]

        with seeded_database.begin() as connection:
            connection.execute(update(models.research_cache).values(retrieved_at=datetime.now(UTC) - timedelta(days=8)))
        assert client.get(bakery).json()["status"] == "expired"
        assert client.post(f"{bakery}/refresh", json={}).json()["provenance"] == "cached"

        confirm_profile(client, "salon", "bakery", "slow_hours")
        fallback = client.post(f"{salon}/refresh", json={}).json()
        assert fallback["status"] == "provider_unavailable"
        assert fallback["provenance"] == "curated"
        assert fake.calls[-1].objective == "slow_hours"


def test_openai_research_accepts_only_sources_verified_by_web_search():
    def respond(request):
        body = json.loads(request.content)
        assert body["store"] is False
        assert body["tool_choice"] == "required"
        assert body["tools"][0]["type"] == "web_search"
        assert json.loads(body["input"]) == {"business_category": "Bakery", "objective": "increase the average basket value"}
        strategies = [
            dict(kind="bundle", title="Pair items", summary="Try a bundle.", source_url=SOURCE),
            dict(kind="add_on", title="Invented", summary="Test an add-on.", source_url="https://example.test/invented"),
        ]
        return httpx.Response(200, json={
            "id": "resp_demo", "object": "response", "status": "completed",
            "output": [{
                "type": "web_search_call", "id": "ws_demo", "status": "completed",
                "action": {"type": "search", "query": "bakery bundles", "sources": [{"type": "url", "url": SOURCE}]},
            }, {
                "type": "message", "id": "msg_demo", "role": "assistant", "status": "completed",
                "content": [{
                    "type": "output_text", "text": json.dumps({"strategies": strategies}),
                    "annotations": [{
                        "type": "url_citation", "url": SOURCE, "title": "Pastry guide", "start_index": 0, "end_index": 4,
                    }],
                }],
            }],
        })

    with OpenAI(api_key="testing", base_url="https://example.test/v1",
                http_client=httpx.Client(transport=httpx.MockTransport(respond))) as client:
        context = ResearchContext("1", "bakery", "Bakery", "basket_value")
        results = OpenAIResearchProvider("gpt-5.4-mini", client).search(context)
    assert len(results) == 1
    assert results[0].source_title == "Pastry guide"
    assert str(results[0].source_url) == SOURCE


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_RESEARCH") != "1", reason="Live OpenAI web research smoke test")
def test_live_openai_research(seeded_database, monkeypatch):
    assert os.getenv("OPENAI_API_KEY"), "Configure OPENAI_API_KEY in the API environment"
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        for merchant in ("bakery", "salon"):
            confirm_profile(client, merchant, merchant)
            path = f"/api/v1/merchants/{merchant}/research"
            result = client.post(f"{path}/refresh", json={"force": True}).json()
            assert result["status"] == "ready", result
            assert result["provenance"] == "live"
            assert result["retrieved_at"]
            assert result["strategies"] and all(entry["source_url"] for entry in result["strategies"])
            assert client.get(path).json()["provenance"] == "cached"
