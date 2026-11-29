import json
import os
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.main import app
from merchantmind.openai_client import DEFAULT_MODEL
from merchantmind.research_provider import (
    OpenAIResearchProvider,
    ResearchContext,
    ResearchUnavailable,
    Strategy,
    get_research_provider,
)


SOURCE = "https://example.test/pastry-guide"


class FakeResearch:
    name = "openai"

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

        with seeded_database.begin() as connection:
            connection.execute(update(models.research_cache).values(provider="groq"))
        confirm_profile(client, "salon", "bakery")
        cached = client.post(f"{salon}/refresh", json={}).json()
        assert cached["provenance"] == "cached"
        assert cached["provider"] == "groq"
        assert cached["retrieved_at"] == live["retrieved_at"]
        assert len(fake.calls) == 1

        fake.unavailable = True
        cached = client.post(f"{bakery}/refresh", json={"force": True}).json()
        assert cached["status"] == "provider_unavailable"
        assert cached["provenance"] == "cached"
        assert cached["provider"] == "groq"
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

        fake.unavailable = False
        assert client.post(f"{bakery}/refresh", json={"force": True}).json()["provenance"] == "live"
        cached = client.get(bakery).json()
        assert (cached["provenance"], cached["provider"]) == ("cached", "openai")


SEARCH_CALL = {"id": "ws_demo", "type": "web_search_call", "status": "completed",
               "action": {"type": "search", "query": "bakery pastry bundles"}}


def cited_text(note, url=SOURCE, title="Pastry guide", *, offset=0):
    return {"type": "url_citation", "url": url, "title": title,
            "start_index": offset, "end_index": offset + len(note)}


@pytest.mark.parametrize("short_rate_limit", [False, True])
def test_openai_research_accepts_only_annotated_sources(short_rate_limit, monkeypatch, openai_client_for, openai_response):
    search_topic = {"business_category": "Bakery", "objective": "increase the average basket value"}
    note = "Try a pastry bundle."
    extra_line = "\nDo not use unannotated notes. https://example.test/invented\n"
    invalid_note = "This note has an invalid link."
    requests = []
    delays = []
    monkeypatch.setattr("merchantmind.research_provider.sleep", delays.append)

    def respond(request):
        assert request.url.host == "api.openai.com"
        assert request.url.path == "/v1/responses"
        body = json.loads(request.content)
        requests.append(body)
        assert body["model"] == "gpt-5.4-mini"
        assert body["store"] is False
        if len(requests) == 1:
            assert body["tool_choice"] == "required"
            assert body["tools"] == [{"type": "web_search", "search_context_size": "low"}]
            assert json.loads(body["input"]) == search_topic
            return openai_response(
                tools=[SEARCH_CALL], status="incomplete" if short_rate_limit else "completed",
                incomplete_reason="max_output_tokens" if short_rate_limit else None,
                content=[{"type": "output_text", "text": note + extra_line + invalid_note, "annotations": [
                    cited_text(note), cited_text(note, title="Duplicate"),
                    cited_text(invalid_note, "javascript:alert(1)", offset=len(note + extra_line)),
                ]}],
            )

        assert "tools" not in body
        assert body["text"]["format"]["strict"] is True
        assert json.loads(body["input"]) == {
            **search_topic, "sources": [{"id": 1, "title": "Pastry guide", "note": note}],
        }
        if short_rate_limit and len(requests) == 2:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={
                "error": {"message": "Rate limit reached"},
            })
        return openai_response(data={"strategies": [
            dict(kind="bundle", title="Pair items", summary="Try a bundle.", source_id=1),
            dict(kind="add_on", title="Invented", summary="Test an add-on.", source_id=99),
        ]})

    with openai_client_for(respond) as client:
        context = ResearchContext("1", "bakery", "Bakery", "basket_value")
        results = OpenAIResearchProvider("gpt-5.4-mini", client).search(context)
    assert len(requests) == (3 if short_rate_limit else 2)
    assert delays == ([2.1] if short_rate_limit else [])
    assert len(results) == 1
    assert results[0].source_title == "Pastry guide"
    assert str(results[0].source_url) == SOURCE


@pytest.mark.parametrize("failure", ["no_citations", "no_search", "rate_limit", "timeout"])
def test_openai_research_failures_use_fallback(failure, openai_client_for, openai_response):
    calls = []

    def respond(request):
        calls.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("Timed out", request=request)
        if len(calls) > 1:
            return httpx.Response(429, json={"error": {"message": "Rate limit reached"}})
        note = f"Try pairing pastries. {SOURCE}"
        return openai_response(
            tools=[] if failure == "no_search" else [SEARCH_CALL],
            content=[{"type": "output_text", "text": note,
                      "annotations": [] if failure == "no_citations" else [cited_text(note)]}],
        )

    with openai_client_for(respond) as client, pytest.raises(ResearchUnavailable):
        context = ResearchContext("1", "bakery", "Bakery", "basket_value")
        OpenAIResearchProvider(DEFAULT_MODEL, client).search(context)
    assert len(calls) == (2 if failure == "rate_limit" else 1)


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_RESEARCH") != "1", reason="Live OpenAI web research smoke test")
@pytest.mark.parametrize(("merchant", "category"), [("bakery", "bakery"), ("salon", "barbershop")])
def test_live_openai_research(seeded_database, monkeypatch, merchant, category):
    assert os.getenv("OPENAI_API_KEY"), "Configure OPENAI_API_KEY in the API environment"
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        confirm_profile(client, merchant, category)
        path = f"/api/v1/merchants/{merchant}/research"
        result = client.post(f"{path}/refresh", json={"force": True}).json()
        assert result["status"] == "ready", result
        assert result["provenance"] == "live"
        assert result["provider"] == "openai"
        assert datetime.fromisoformat(result["retrieved_at"]).utcoffset() == timedelta(0)
        assert result["strategies"] and all(entry["source_url"] for entry in result["strategies"])
        cached = client.post(f"{path}/refresh", json={}).json()
        assert cached["provenance"] == "cached"
        assert cached["retrieved_at"] == result["retrieved_at"]
        assert cached["strategies"] == result["strategies"]
