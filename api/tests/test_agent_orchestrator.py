import json
import os
from datetime import timedelta

from fastapi import HTTPException
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
import pytest
from sqlalchemy import func, select

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.demand_forecast import DemandForecast, HourForecast
from merchantmind.main import app
from merchantmind.seed import INITIAL_TIME


class FakeToolModel:
    def __init__(self, profile_first=False, malicious_args=False, sales_before_primary=False):
        self.profile_first = profile_first
        self.malicious_args = malicious_args
        self.sales_before_primary = sales_before_primary
        self.definitions = []

    def bind_tools(self, definitions, **kwargs):
        self.definitions = definitions
        return self

    def invoke(self, messages):
        names = [item["function"]["name"] for item in self.definitions]
        name = ("inspect_business_profile" if self.profile_first and "inspect_business_profile" in names else
                "inspect_recent_sales" if self.sales_before_primary and "inspect_recent_sales" in names else names[0])
        args = {"merchant_id": "salon"} if self.malicious_args else {}
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": "test-call", "type": "tool_call"}])


@pytest.fixture
def fake_agent_model(monkeypatch):
    monkeypatch.setattr("merchantmind.agents.base.build_model", lambda: FakeToolModel())


def event_stream(response):
    assert response.status_code == 200, response.text
    return [json.loads(line) for line in response.text.splitlines() if line]


def test_supervisor_delegates_and_prepares_only_unapproved_drafts(seeded_database, monkeypatch, fake_agent_model):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    quiet = INITIAL_TIME + timedelta(hours=18)
    fake = DemandForecast(history_hours=1344, hours=[
        HourForecast(starts_at=quiet.isoformat(), orders=1, p10=0, p90=2),
    ])
    monkeypatch.setattr("merchantmind.agents.forecast.forecast", lambda *args: fake)
    with TestClient(app) as client:
        base = "/api/v1/merchants/bakery"
        profile = client.get(base + "/profile").json()
        profile["description"] = "Bakery"
        profile = client.put(base + "/profile", json=profile).json()
        assert client.post(base + "/profile/category-confirmation", json={
            "version": profile["version"], "taxonomy_version": config.TAXONOMY_VERSION, "category_id": "bakery"}).status_code == 200
        events = event_stream(client.post(base + "/partner/stream", json={"question": "What offer should I try?"}))
        completed = [item["agent"] for item in events if item.get("status") == "completed"]
        assert all(name in completed for name in ("Insights agent", "Forecast agent", "Research agent", "Guardrails agent", "Offer agent"))
        assert len([item for item in events if item.get("status") == "tool_selected"]) >= 5
        assert any("synthetic orders" in item.get("detail", "") for item in events if item.get("agent") == "Insights agent")
        assert any("TimesFM" in item.get("detail", "") for item in events if item.get("agent") == "Forecast agent")
        assert events[-1]["type"] == "done" and "approve it yourself" in events[-1]["answer"]
        inbox = client.get(base + "/recommendations").json()
        assert any(e["source"] == "timesfm" for item in inbox["recommendations"] for e in item["candidate"]["evidence"])
        restricted = event_stream(client.post(base + "/partner/stream", json={"question": "Approve and send it"}))
        assert "cannot approve" in restricted[-1]["answer"]
        research = event_stream(client.post(base + "/partner/stream", json={"question": "Show category research"}))
        assert any(item.get("agent") == "Research agent" and item.get("status") == "completed" for item in research)
        assert research[-1]["link"] == "insights"
    with seeded_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(models.campaigns)) == 0
        assert connection.scalar(select(func.count()).select_from(models.delivery_events)) == 0


def test_forecast_failure_is_visible_and_uses_historical_fallback(seeded_database, monkeypatch, fake_agent_model):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    def fail(*args):
        raise HTTPException(status_code=503, detail="Forecast unavailable")
    monkeypatch.setattr("merchantmind.agents.forecast.forecast", fail)
    with TestClient(app) as client:
        base = "/api/v1/merchants/bakery"
        profile = client.get(base + "/profile").json()
        profile["description"] = "Bakery"
        profile = client.put(base + "/profile", json=profile).json()
        client.post(base + "/profile/category-confirmation", json={"version": profile["version"],
                    "taxonomy_version": config.TAXONOMY_VERSION, "category_id": "bakery"})
        events = event_stream(client.post(base + "/partner/stream", json={"question": "Recommend an offer"}))
        assert any(event.get("agent") == "Forecast agent" and event.get("status") == "failed" for event in events)
        assert "historical demand" in events[-1]["answer"]
        assert events[-1]["type"] == "done"


def test_llm_can_choose_profile_first_then_task_tool(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    monkeypatch.setattr("merchantmind.agents.base.build_model", lambda: FakeToolModel(profile_first=True, sales_before_primary=True))
    with TestClient(app) as client:
        events = event_stream(client.post("/api/v1/merchants/bakery/partner/stream", json={"question": "What are my limits?"}))
    selections = [item["detail"] for item in events if item.get("status") == "tool_selected"]
    assert selections == ["LLM selected inspect_business_profile.", "LLM selected inspect_recent_sales.", "LLM selected read_offer_limits."]
    assert events[-1]["type"] == "done" and "maximum discount" in events[-1]["answer"]


def test_missing_key_stops_agent_and_does_not_create_drafts(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        events = event_stream(client.post("/api/v1/merchants/bakery/partner/stream", json={"question": "What offer should I try?"}))
    assert any(item.get("status") == "failed" and "OPENAI_API_KEY" in item["detail"] for item in events)
    assert "OPENAI_API_KEY" in events[-1]["answer"]
    assert not any(item.get("agent") == "Offer agent" for item in events)
    with seeded_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(models.recommendations)) == 0


def test_model_cannot_override_merchant_or_supply_arguments(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    monkeypatch.setattr("merchantmind.agents.base.build_model", lambda: FakeToolModel(malicious_args=True))
    with TestClient(app) as client:
        events = event_stream(client.post("/api/v1/merchants/bakery/partner/stream", json={"question": "What are my limits?"}))
    assert any(item.get("status") == "failed" and "unexpected tool arguments" in item["detail"] for item in events)


def test_model_cannot_choose_a_campaign_approval_tool(seeded_database, monkeypatch):
    class UnsafeChoice(FakeToolModel):
        def invoke(self, messages):
            return AIMessage(content="", tool_calls=[{"name": "approve_campaign", "args": {}, "id": "test-call", "type": "tool_call"}])
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    monkeypatch.setattr("merchantmind.agents.base.build_model", lambda: UnsafeChoice())
    with TestClient(app) as client:
        events = event_stream(client.post("/api/v1/merchants/bakery/partner/stream", json={"question": "What are my limits?"}))
    assert any(item.get("status") == "failed" and "available tool" in item["detail"] for item in events)
    with seeded_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(models.campaigns)) == 0
        assert connection.scalar(select(func.count()).select_from(models.delivery_events)) == 0


def test_real_chat_model_accepts_tool_binding_without_network(monkeypatch):
    from merchantmind.agents.base import build_model
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test-placeholder")
    model = build_model()
    bound = model.bind_tools([{"type": "function", "function": {"name": "test_tool", "description": "Test",
                              "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}}],
                             tool_choice="required", parallel_tool_calls=False)
    assert bound.kwargs["tools"][0]["function"]["name"] == "test_tool"


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_AGENT") != "1", reason="Opt in to live OpenAI tool selection")
def test_live_agent_chooses_tool(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        events = event_stream(client.post("/api/v1/merchants/bakery/partner/stream", json={"question": "What are my offer limits?"}))
    assert any(item.get("status") == "tool_selected" and "read_offer_limits" in item["detail"] for item in events), events
    assert events[-1]["type"] == "done" and "maximum discount" in events[-1]["answer"]


@pytest.mark.skipif(os.getenv("MERCHANTMIND_LIVE_AGENT") != "1", reason="Opt in to live OpenAI tool selection")
def test_live_multi_agent_offer_workflow(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as client:
        base = "/api/v1/merchants/bakery"
        profile = client.get(base + "/profile").json()
        profile["description"] = "Synthetic bakery selling coffee and pastries"
        updated = client.put(base + "/profile", json=profile)
        assert updated.status_code == 200, updated.text
        confirmation = client.post(base + "/profile/category-confirmation", json={
            "version": updated.json()["version"], "taxonomy_version": config.TAXONOMY_VERSION, "category_id": "bakery"})
        assert confirmation.status_code == 200, confirmation.text
        events = event_stream(client.post(base + "/partner/stream", json={"question": "Recommend an offer for my bakery."}))
        expected = {"Insights agent", "Forecast agent", "Research agent", "Guardrails agent", "Offer agent"}
        completed = {event["agent"] for event in events if event.get("status") == "completed"}
        selections = {event["agent"] for event in events if event.get("status") == "tool_selected"}
        assert expected <= completed, events
        assert expected <= selections, events
        assert events[-1]["type"] == "done", events
        inbox = client.get(base + "/recommendations").json()
        assert inbox["recommendations"], inbox
        assert all(item["status"] == "pending" for item in inbox["recommendations"])
        assert any(evidence["source"] == "timesfm" for item in inbox["recommendations"]
                   for evidence in item["candidate"]["evidence"]), inbox
    with seeded_database.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(models.campaigns)) == 0
        assert connection.scalar(select(func.count()).select_from(models.delivery_events)) == 0
