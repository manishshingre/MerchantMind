from fastapi.testclient import TestClient
import httpx

from merchantmind import config
from merchantmind.database import get_engine
from merchantmind.main import app


def test_forecast_uses_complete_merchant_history_and_masks_closed_hours(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    requests = []

    def fake_post(url, json, timeout):
        requests.append(json)
        return httpx.Response(200, json={"hours": [[4, 2, 6]] * 24}, request=httpx.Request("POST", url))

    monkeypatch.setattr("merchantmind.demand_forecast.httpx.post", fake_post)
    with TestClient(app) as client:
        result = client.get("/api/v1/merchants/bakery/demand-forecast")
    assert result.status_code == 200
    assert len(requests[0]["values"]) == 56 * 24
    assert requests[0]["horizon"] == 24
    hours = result.json()["hours"]
    assert hours[0]["orders"] == 4  # 18:00 IST, still open
    assert hours[2]["orders"] == 0  # 20:00 IST, closed
    assert hours[0]["is_open"] is True and hours[2]["is_open"] is False
    assert hours[0]["p10"] == 2 and hours[0]["p90"] == 6


def test_unavailable_forecaster_is_explicit(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    def fail(*args, **kwargs):
        raise httpx.ConnectError("offline")
    monkeypatch.setattr("merchantmind.demand_forecast.httpx.post", fail)
    with TestClient(app) as client:
        response = client.get("/api/v1/merchants/bakery/demand-forecast")
    assert response.status_code == 503


def test_sparse_history_does_not_treat_unobserved_weeks_as_zero(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    def should_not_run(*args, **kwargs):
        raise AssertionError("TimesFM must not receive padded sparse history")
    monkeypatch.setattr("merchantmind.demand_forecast.httpx.post", should_not_run)
    with TestClient(app) as client:
        response = client.get("/api/v1/merchants/dairy-sparse/demand-forecast")
        backtest = client.get("/api/v1/merchants/dairy-sparse/forecast-backtest")
    assert response.status_code == 503
    assert "four weeks" in response.json()["detail"]
    assert backtest.status_code == 503 and "four weeks" in backtest.json()["detail"]


def test_zero_demand_is_open_and_partial_closing_hour_is_marked(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    def fake_post(url, json, timeout):
        return httpx.Response(200, json={"hours": [[0, 0, 4]] * 24}, request=httpx.Request("POST", url))
    monkeypatch.setattr("merchantmind.demand_forecast.httpx.post", fake_post)
    with TestClient(app) as client:
        profile = client.get("/api/v1/merchants/bakery/profile").json()
        profile["description"] = "Bakery with an early close"
        sunday = next(row for row in profile["operating_hours"] if row["weekday"] == 6)
        sunday["closes_at"] = "19:15:00"
        assert client.put("/api/v1/merchants/bakery/profile", json=profile).status_code == 200
        response = client.get("/api/v1/merchants/bakery/demand-forecast")
    hours = response.json()["hours"]
    assert hours[0]["is_open"] and hours[0]["orders"] == 0
    assert hours[1]["is_open"] and hours[1]["p90"] == 1
    assert hours[1]["open_from"].endswith("19:00:00+05:30")
    assert hours[1]["open_until"].endswith("19:15:00+05:30")
    assert not hours[2]["is_open"]


def test_backtest_uses_only_preceding_data_for_each_day(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    histories = []
    def fake_post(url, json, timeout):
        histories.append(json["values"])
        return httpx.Response(200, json={"hours": [[2, 0, 10]] * 24}, request=httpx.Request("POST", url))
    monkeypatch.setattr("merchantmind.demand_forecast.httpx.post", fake_post)
    with TestClient(app) as client:
        response = client.get("/api/v1/merchants/bakery/forecast-backtest?days=2")
    assert response.status_code == 200
    result = response.json()
    assert result["days"] == 2 and result["training_days"] == 54
    assert result["open_hours"] == 24
    assert len(histories) == 2 and len(histories[0]) == 54 * 24
    assert histories[0][24:] == histories[1][:-24]
    assert result["timesfm_mae_orders"] is not None
