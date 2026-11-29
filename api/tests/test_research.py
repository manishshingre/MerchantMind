import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from groq import Groq
from sqlalchemy import update

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.groq_client import DEFAULT_MODEL
from merchantmind.main import app
from merchantmind.research_provider import (
    GroqResearchProvider,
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
    taxonomy = client.get("/api/v1/taxonomy").json()
    confirmed = client.post(f"{profile_path}/category-confirmation", json={
        "version": saved.json()["version"], "taxonomy_version": taxonomy["version"], "category_id": category,
    })
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def test_research_shares_only_category_and_objective_cache_with_clear_fallback(seeded_database, monkeypatch):
    fake = FakeResearch()
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    monkeypatch.setitem(app.dependency_overrides, get_research_provider, lambda: fake)
    bakery = "/api/v1/merchants/bakery/research"
    salon = "/api/v1/merchants/salon/research"
    with TestClient(app) as client:
        assert client.get(bakery).json()["status"] == "category_required"
        profile = confirm_profile(client, "bakery", "bakery")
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
        assert fake.calls == [ResearchContext(profile["taxonomy_version"], "bakery", "Bakery", "basket_value")]

        confirm_profile(client, "salon", "bakery")
        cached = client.post(f"{salon}/refresh", json={}).json()
        assert cached["provenance"] == "cached"
        assert cached["retrieved_at"] == live["retrieved_at"]
        assert len(fake.calls) == 1

        with seeded_database.begin() as connection:
            connection.execute(update(models.research_cache).values(provider="openai"))
        fake.unavailable = True
        cached = client.post(f"{bakery}/refresh", json={"force": True}).json()
        assert cached["status"] == "provider_unavailable"
        assert cached["provenance"] == "cached"
        assert cached["provider"] == "openai"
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


def completion(message, finish_reason="stop"):
    return httpx.Response(200, json={
        "id": "chat_demo", "object": "chat.completion", "created": 0, "model": DEFAULT_MODEL,
        "choices": [{"index": 0, "finish_reason": finish_reason, "message": {"role": "assistant", **message}}],
    })


@pytest.mark.parametrize("short_rate_limit", [False, True])
def test_groq_research_accepts_only_sources_verified_by_browser_search(short_rate_limit, monkeypatch):
    search_topic = {"business_category": "Bakery", "objective": "increase the average basket value"}
    requests = []
    delays = []
    monkeypatch.setattr("merchantmind.research_provider.sleep", delays.append)

    def respond(request):
        assert request.url.host == "api.groq.com"
        assert request.url.path == "/openai/v1/chat/completions"
        body = json.loads(request.content)
        requests.append(body)
        assert body["model"] == DEFAULT_MODEL
        if len(requests) == 1:
            assert body["tool_choice"] == "required"
            assert body["tools"] == [{"type": "browser_search"}]
            assert "citation_options" not in body
            assert "response_format" not in body
            assert json.loads(body["messages"][1]["content"]) == search_topic
            return completion({
                "content": "A bakery can pair items. https://example.test/invented",
                "executed_tools": [{
                    "type": "function", "name": "browser.search", "index": 0, "arguments": "{}",
                    "search_results": {"results": [
                        {"url": SOURCE, "title": "Pastry guide"},
                        *[{"url": f"https://example.test/guide-{number}", "title": f"Guide {number}"}
                          for number in range(3)],
                        {"url": "javascript:alert(1)", "title": "Invalid link"},
                    ]},
                }, {
                    "type": "function", "name": "browser.open", "index": 1, "arguments": "{}",
                    "search_results": {"results": [
                        {"url": SOURCE, "title": "Browser window title", "content": "Try a pastry bundle."},
                    ]},
                }],
            }, finish_reason="length" if short_rate_limit else "stop")

        assert "tools" not in body
        assert body["response_format"]["json_schema"]["strict"] is True
        payload = json.loads(body["messages"][1]["content"])
        assert len(payload["sources"]) == 3
        assert payload["sources"][0] == {"id": 1, "title": "Pastry guide", "excerpt": "Try a pastry bundle."}
        if short_rate_limit and len(requests) == 2:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={
                "error": {"message": "Free plan limit reached"},
            })
        return completion({"content": json.dumps({"strategies": [
            dict(kind="bundle", title="Pair items", summary="Try a bundle.", source_id=1),
            dict(kind="add_on", title="Invented", summary="Test an add-on.", source_id=99),
        ]})})

    with Groq(api_key="testing", max_retries=0, base_url="https://api.groq.com",
              http_client=httpx.Client(transport=httpx.MockTransport(respond))) as client:
        context = ResearchContext("1", "bakery", "Bakery", "basket_value")
        results = GroqResearchProvider(DEFAULT_MODEL, DEFAULT_MODEL, client).search(context)
    assert len(requests) == (3 if short_rate_limit else 2)
    assert delays == ([2.1] if short_rate_limit else [])
    assert len(results) == 1
    assert results[0].source_title == "Pastry guide"
    assert str(results[0].source_url) == SOURCE


@pytest.mark.parametrize("has_metadata", [False, True])
def test_groq_research_falls_back_on_missing_sources_or_rate_limited_extraction(has_metadata):
    calls = []

    def respond(request):
        calls.append(request)
        if len(calls) > 1:
            return httpx.Response(429, json={"error": {"message": "Free plan limit reached"}})
        message = {"content": f"Try pairing pastries. {SOURCE}"}
        if has_metadata:
            message["executed_tools"] = [{
                "type": "function", "name": "browser.open", "index": 0, "arguments": "{}",
                "browser_results": [{"url": SOURCE, "title": "Pastry guide"}],
            }]
        return completion(message)

    with Groq(api_key="testing", max_retries=0, base_url="https://api.groq.com",
              http_client=httpx.Client(transport=httpx.MockTransport(respond))) as client, pytest.raises(ResearchUnavailable):
        context = ResearchContext("1", "bakery", "Bakery", "basket_value")
        GroqResearchProvider(DEFAULT_MODEL, DEFAULT_MODEL, client).search(context)
    assert len(calls) == (2 if has_metadata else 1)


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_RESEARCH") != "1", reason="Live Groq web research smoke test")
@pytest.mark.parametrize(("merchant", "category"), [("bakery", "bakery"), ("salon", "barbershop")])
def test_live_groq_research(seeded_database, monkeypatch, merchant, category):
    assert os.getenv("GROQ_API_KEY"), "Configure GROQ_API_KEY in the API environment"
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        confirm_profile(client, merchant, category)
        path = f"/api/v1/merchants/{merchant}/research"
        result = client.post(f"{path}/refresh", json={"force": True}).json()
        assert result["status"] == "ready", result
        assert result["provenance"] == "live"
        assert result["provider"] == "groq"
        assert datetime.fromisoformat(result["retrieved_at"]).utcoffset() == timedelta(0)
        assert result["strategies"] and all(entry["source_url"] for entry in result["strategies"])
        assert client.get(path).json()["provenance"] == "cached"
