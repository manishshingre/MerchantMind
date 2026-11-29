from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.main import app
from merchantmind.offers import Candidate
from merchantmind.seed import INITIAL_TIME


@pytest.fixture
def client(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    def unavailable(*args, **kwargs):
        from fastapi import HTTPException
        raise HTTPException(status_code=503, detail="Forecast unavailable")
    monkeypatch.setattr("merchantmind.growth_workflow.get_demand_forecast", unavailable)
    with TestClient(app) as instance:
        yield instance


def endpoint(merchant, resource):
    return f"/api/v1/merchants/{merchant}/{resource}"


def profile(client, merchant, **changes):
    url = endpoint(merchant, "profile")
    draft = client.get(url).json()
    draft.update(changes)
    response = client.put(url, json=draft)
    assert response.status_code == 200, response.text
    return response.json()


def confirm(client, merchant, objective="slow_hours"):
    version = profile(client, merchant, description=f"Synthetic {merchant} business", objective=objective)["version"]
    response = client.post(endpoint(merchant, "profile/category-confirmation"), json={
        "version": version, "taxonomy_version": "1", "category_id": merchant,
    })
    assert response.status_code == 200, response.text
    return response.json()


def generate(client, merchant):
    response = client.post(endpoint(merchant, "recommendations/generate"))
    assert response.status_code == 200, response.text
    return response.json()


def decision(client, merchant, card, action="approve", **extra):
    request = {"version": card["version"], "idempotency_key": str(uuid4()), "action": action, **extra}
    return client.post(endpoint(merchant, f"recommendations/{card['id']}/decision"), json=request)


def advance(client, merchant, target):
    result = client.post(f"/api/v1/demo/merchants/{merchant}/clock/advance", json={"as_of": target})
    assert result.status_code == 200, result.text
    return result.json()


def campaign(client, merchant, campaign_id):
    response = client.get(endpoint(merchant, f"campaigns/{campaign_id}"))
    assert response.status_code == 200, response.text
    return response.json()


def test_stable_rank_clearance_stock_and_full_salon_cost(client, seeded_database):
    confirm(client, "bakery")
    confirm(client, "salon", "basket_value")
    bakery = generate(client, "bakery")
    assert generate(client, "bakery") == bakery
    cards = bakery["recommendations"]
    assert len(cards) >= 3
    assert any(card["candidate"]["strategy"] == "clearance" for card in cards)
    assert [card["forecast"]["incremental_profit_paise"] for card in cards] == sorted(
        (card["forecast"]["incremental_profit_paise"] for card in cards), reverse=True,
    )
    salon = generate(client, "salon")
    combo = next(card for card in salon["recommendations"] if card["candidate"]["strategy"] == "service_bundle")
    candidate = Candidate.model_validate(combo["candidate"])
    assert {item.id for item in candidate.items} == {"haircut", "beard-trim"}
    assert candidate.unit_cost == 17_500
    assert candidate.redemption_cap <= 5
    with seeded_database.begin() as connection:
        stock = models.stock_observations
        connection.execute(update(stock).where(stock.c.merchant_id == "bakery").values(merchant_confirmed=False))
    fresh = generate(client, "bakery")
    assert all(card["candidate"]["strategy"] != "clearance" for card in fresh["recommendations"])
    assert any("fresh merchant-confirmed stock" in reason for reason in fresh["blocked"])
    draft = client.get(endpoint("bakery", "profile")).json()
    draft["guardrails"]["budget_paise"] = 0
    profile(client, "bakery", guardrails=draft["guardrails"])
    blocked = generate(client, "bakery")
    assert blocked["recommendations"] == []
    assert any("budget" in reason for reason in blocked["blocked"])


def test_versioned_approval_concurrent_delivery_and_scoped_assignments(client, seeded_database):
    confirm(client, "bakery")
    cards = generate(client, "bakery")["recommendations"]
    original = cards[0]
    edit = decision(client, "bakery", original, "edit", discount_bps=700)
    assert edit.status_code == 200, edit.text
    assert edit.json()["version"] == 2
    assert edit.json()["campaign_id"] is None
    assert decision(client, "bakery", original).status_code == 409

    edited = client.get(endpoint("bakery", "recommendations")).json()["recommendations"][0]
    assert edited["status"] == "pending"
    url = endpoint("bakery", f"recommendations/{edited['id']}/decision")
    request = {"version": 2, "idempotency_key": "concurrent-retry", "action": "approve"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(url, json=request), range(2)))
    assert all(response.status_code == 200 for response in responses), [response.text for response in responses]
    assert responses[0].json() == responses[1].json()
    campaign_id = responses[0].json()["campaign_id"]
    assert client.get(endpoint("salon", f"campaigns/{campaign_id}")).status_code == 404
    scheduled = campaign(client, "bakery", campaign_id)
    assert scheduled["delivered_count"] == 0
    assert scheduled["treatment_count"] == scheduled["holdout_count"] >= 10
    starts_at = scheduled["starts_at"]
    advance(client, "bakery", starts_at)
    deliver_path = endpoint("bakery", f"campaigns/{campaign_id}/deliver")
    with ThreadPoolExecutor(max_workers=2) as pool:
        repeated = list(pool.map(lambda _: client.post(deliver_path), range(2)))
    assert all(item.json()["delivered_count"] == scheduled["treatment_count"] for item in repeated)
    with seeded_database.connect() as connection:
        sends, arms, decisions = models.delivery_events, models.assignments, models.decisions
        rows = connection.execute(select(arms.c.arm, decisions.c.action, sends.c.customer_id).select_from(
            sends.join(arms, (sends.c.merchant_id == arms.c.merchant_id)
            & (sends.c.campaign_id == arms.c.campaign_id) & (sends.c.customer_id == arms.c.customer_id))
            .join(decisions, (sends.c.merchant_id == decisions.c.merchant_id)
                  & (sends.c.approval_key == decisions.c.idempotency_key))
        )).all()
    assert len(rows) == len({customer for _, _, customer in rows}) == scheduled["treatment_count"]
    assert {(arm, action) for arm, action, _ in rows} == {("treatment", "approve")}


@pytest.mark.parametrize("case", ["opt_out", "budget", "stop"])
def test_delivery_rechecks_current_limits_and_honors_stop(client, seeded_database, case):
    confirm(client, "bakery")
    cards = generate(client, "bakery")["recommendations"]
    approved = decision(client, "bakery", cards[0])
    assert approved.status_code == 200, approved.text
    campaign_id = approved.json()["campaign_id"]
    planned = campaign(client, "bakery", campaign_id)
    overlapping = next(card for card in cards[1:] if card["candidate"]["starts_at"] == planned["starts_at"])
    assert decision(client, "bakery", overlapping).status_code == 409
    if case == "opt_out":
        with seeded_database.begin() as connection:
            arms = models.assignments
            customer = connection.scalar(select(arms.c.customer_id).where(
                arms.c.campaign_id == campaign_id, arms.c.arm == "treatment",
            ).limit(1))
            customers = models.customers
            connection.execute(update(customers).where(
                customers.c.merchant_id == "bakery", customers.c.id == customer,
            ).values(marketing_consent=False))
    elif case == "budget":
        current = client.get(endpoint("bakery", "profile")).json()
        current["guardrails"]["budget_paise"] = 1
        profile(client, "bakery", guardrails=current["guardrails"])
    else:
        stopped = client.post(endpoint("bakery", f"campaigns/{campaign_id}/stop"))
        assert stopped.json()["status"] == "stopped"
    advance(client, "bakery", planned["ends_at"])
    actual = campaign(client, "bakery", campaign_id)
    assert actual["result"]["outcome"] == "inconclusive"
    assert actual["delivered_count"] == (planned["treatment_count"] - 1 if case == "opt_out" else 0)
    assert client.get(endpoint("bakery", "learning")).json() == []


@pytest.mark.parametrize("scenario", ["profitable", "loss", "inconclusive"])
def test_measured_results_learn_once_and_change_next_offer_ranking(client, seeded_database, scenario):
    confirm(client, "bakery")
    cards = generate(client, "bakery")["recommendations"]
    # Use the best alternate strategy whose next ordinary window is far enough for another test.
    choice = next(card for card in cards if card["candidate"]["strategy"] not in
                  {cards[0]["candidate"]["strategy"], "clearance"})
    strategy = choice["candidate"]["strategy"]
    response = decision(client, "bakery", choice, scenario=scenario)
    assert response.status_code == 200, response.text
    campaign_id = response.json()["campaign_id"]
    planned = campaign(client, "bakery", campaign_id)
    advance(client, "bakery", planned["ends_at"])
    result = campaign(client, "bakery", campaign_id)["result"]
    assert result["outcome"] == scenario, result
    if scenario == "loss":
        assert result["estimated_total_revenue_paise"] > 0
        assert result["ci95_high_paise"] < 0
    elif scenario == "profitable":
        assert result["ci95_low_paise"] > 0
    before_retry = client.get(endpoint("bakery", "learning")).json()
    advance(client, "bakery", planned["ends_at"])
    assert client.get(endpoint("bakery", "learning")).json() == before_retry
    after = generate(client, "bakery")["recommendations"]
    if scenario == "inconclusive":
        assert before_retry == []
    else:
        assert before_retry[0]["observations"] == 1
    if scenario == "loss":
        assert all(card["candidate"]["strategy"] != strategy for card in after)
    if scenario == "profitable":
        assert after[0]["candidate"]["strategy"] == strategy
        assert after[0]["candidate"]["assumptions"]["learning_preference"] > 0
        with seeded_database.begin() as connection:
            table = models.learning
            connection.execute(delete(table).where(table.c.merchant_id == "bakery"))
        without_learning = generate(client, "bakery")["recommendations"]
        assert without_learning[0]["candidate"]["strategy"] != after[0]["candidate"]["strategy"]


def test_reset_and_expired_recommendation_are_merchant_scoped(client):
    salon = confirm(client, "salon")
    confirm(client, "bakery")
    card = generate(client, "bakery")["recommendations"][0]
    advance(client, "bakery", card["candidate"]["starts_at"])
    assert decision(client, "bakery", card).status_code == 409
    reset = client.post("/api/v1/demo/merchants/bakery/reset", json={"confirm": True})
    assert reset.status_code == 200, reset.text
    assert datetime.fromisoformat(reset.json()["as_of"]) == INITIAL_TIME
    assert client.get(endpoint("bakery", "recommendations")).json()["recommendations"] == []
    assert client.get(endpoint("bakery", "profile")).json()["version"] == 0
    assert client.get(endpoint("salon", "profile")).json() == salon


def test_money_and_guardrail_boundaries_use_integer_paise(client, seeded_database):
    from merchantmind.offers import guardrail_issues
    from merchantmind.profiles import find_merchant, load_profile

    confirm(client, "bakery")
    card = next(item for item in generate(client, "bakery")["recommendations"] if item["candidate"]["strategy"] == "bundle")
    candidate = Candidate.model_validate(card["candidate"])
    assert candidate.list_price == candidate.offer_price + candidate.discount_paise
    expected_budget = candidate.redemption_cap * candidate.discount_paise
    actual_margin = (candidate.offer_price - candidate.unit_cost) * 10_000 // candidate.offer_price
    with seeded_database.connect() as connection:
        loaded = load_profile(connection, find_merchant(connection, "bakery"))
        exact = loaded.guardrails.model_copy(update={
            "max_discount_bps": candidate.discount_bps, "min_margin_bps": actual_margin,
            "budget_paise": expected_budget, "redemption_cap": candidate.redemption_cap,
        })
        assert not guardrail_issues(connection, loaded.model_copy(update={"guardrails": exact}), candidate, INITIAL_TIME)
        for field, boundary, message in [
            ("max_discount_bps", candidate.discount_bps - 1, "discount"),
            ("min_margin_bps", actual_margin + 1, "margin"),
            ("budget_paise", expected_budget - 1, "budget"),
            ("redemption_cap", candidate.redemption_cap - 1, "redemption"),
        ]:
            limits = exact.model_copy(update={field: boundary})
            issues = guardrail_issues(connection, loaded.model_copy(update={"guardrails": limits}), candidate, INITIAL_TIME)
            assert any(message in issue for issue in issues)


def test_sparse_data_offers_show_the_prior_and_explain_missing_items(client, seeded_database):
    from merchantmind.offers import generate_candidates
    from merchantmind.profiles import find_merchant, load_profile
    from merchantmind.seed import DEMO_END

    confirm(client, "bakery", "basket_value")
    with seeded_database.begin() as connection:
        for table in (models.transaction_items, models.transactions):
            connection.execute(delete(table).where(table.c.merchant_id == "bakery"))
    inbox = generate(client, "bakery")
    assert inbox["recommendations"] or inbox["blocked"]
    for card in inbox["recommendations"]:
        assert "category_prior" in {row["source"] for row in card["candidate"]["evidence"]}
    with seeded_database.connect() as connection:
        loaded = load_profile(connection, find_merchant(connection, "bakery"))
        ranked, reasons = generate_candidates(connection, loaded.model_copy(update={"catalogue": []}), INITIAL_TIME, DEMO_END)
    assert not ranked
    assert any("cost evidence" in reason for reason in reasons)


def test_offer_rotation_excludes_customers_at_exposure_limit(client, seeded_database):
    confirm(client, "bakery", "basket_value")
    previously_delivered = []
    sends = models.delivery_events
    for _ in range(2):
        card = generate(client, "bakery")["recommendations"][0]
        response = decision(client, "bakery", card)
        assert response.status_code == 200, response.text
        campaign_id = response.json()["campaign_id"]
        advance(client, "bakery", campaign(client, "bakery", campaign_id)["ends_at"])
        with seeded_database.connect() as connection:
            previously_delivered.append(set(connection.scalars(select(sends.c.customer_id).where(
                sends.c.merchant_id == "bakery", sends.c.campaign_id == campaign_id,
            ))))
    fatigued = previously_delivered[0] & previously_delivered[1]
    assert fatigued
    third = decision(client, "bakery", generate(client, "bakery")["recommendations"][0])
    assert third.status_code == 200, third.text
    arms = models.assignments
    with seeded_database.connect() as connection:
        assigned = set(connection.scalars(select(arms.c.customer_id).where(
            arms.c.merchant_id == "bakery", arms.c.campaign_id == third.json()["campaign_id"],
        )))
    assert assigned.isdisjoint(fatigued)
