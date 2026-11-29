import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from concurrent.futures import ThreadPoolExecutor
from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.main import app


@pytest.fixture
def client(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


def submit(client, kind, body):
    root = f"/api/v1/merchants/bakery/imports/{kind}"
    headers = {"Content-Type": "text/csv"}
    p = client.post(root + "/preview", content=body, headers=headers)
    assert p.status_code == 200, p.text
    headers["X-Preview-Token"] = p.json()["preview_token"]
    return client.post(root + "/commit", content=body, headers=headers), headers


def test_commit_catalogue_and_retry(client, seeded_database):
    body = "item_id,name,kind,price_paise,cost_paise\nnew-item,New item,product,1000,400\n"
    result, headers = submit(client, "catalogue", body)
    assert result.status_code == 200, result.text
    assert result.json()["status"] == "committed"
    retry = client.post("/api/v1/merchants/bakery/imports/catalogue/commit", content=body, headers=headers)
    assert retry.json()["status"] == "already_committed"
    with seeded_database.connect() as conn:
        assert conn.scalar(select(models.catalogue_items.c.name).where(models.catalogue_items.c.merchant_id == "bakery", models.catalogue_items.c.id == "new-item")) == "New item"
        assert conn.scalar(select(models.import_commits.c.actor).where(models.import_commits.c.merchant_id == "bakery")) == "demo-operator"


def test_stale_preview_and_consent_protection(client, seeded_database):
    body = "customer_id,channel,consent,effective_at,evidence_reference\nnew-customer,sms,false,2030-01-01T00:00:00+00:00,form\n"
    result, headers = submit(client, "customer-consent", body)
    assert result.status_code == 200, result.text
    with seeded_database.connect() as conn:
        assert conn.scalar(select(models.consent_channels.c.consent).where(models.consent_channels.c.customer_id == "new-customer")) is False
    old = body.replace("false,2030", "true,2029")
    response, _ = submit(client, "customer-consent", old)
    assert response.status_code == 422
    with seeded_database.connect() as conn:
        assert conn.scalar(select(models.customers.c.marketing_consent).where(models.customers.c.id == "new-customer")) is False
    invalid = client.post("/api/v1/merchants/bakery/imports/customer-consent/commit", content=old, headers=headers)
    assert invalid.status_code == 409


def test_transaction_unknown_cost_replay_and_overlap(client, seeded_database):
    header = "order_id,line_id,occurred_at,customer_id,item_id,quantity,unit_price_paise,unit_cost_paise\n"
    row1 = "190001,1,2026-11-01T10:30:00+05:30,,coffee,1,6500,\n"
    row2 = "190002,1,2026-11-01T10:30:00+05:30,,croissant,1,9000,3500\n"
    result, _ = submit(client, "transaction-lines", header + row1 + row2)
    assert result.status_code == 200, result.text
    with seeded_database.connect() as conn:
        assert conn.execute(select(models.transaction_items.c.unit_cost_paise).where(models.transaction_items.c.merchant_id == "bakery", models.transaction_items.c.transaction_id == 190001)).scalar_one() is None
    result, _ = submit(client, "transaction-lines", header + row2 + row1)
    assert result.status_code == 200, result.text
    assert result.json()["counts"]["duplicate"] == 2
    result, _ = submit(client, "transaction-lines", header + row1 + "190003,1,2026-11-01T10:30:00+05:30,,coffee,1,6500,2000\n")
    assert result.status_code == 200, result.text
    with seeded_database.connect() as conn:
        assert len(conn.execute(select(models.transactions.c.id).where(models.transactions.c.merchant_id == "bakery", models.transactions.c.id.in_([190001, 190002, 190003]))).all()) == 3


def test_concurrent_identical_commit_is_idempotent(client, seeded_database):
    body = "item_id,name,kind,price_paise,cost_paise\nparallel-item,Parallel,product,1000,400\n"
    root = "/api/v1/merchants/bakery/imports/catalogue"
    headers = {"Content-Type": "text/csv"}
    result = client.post(root + "/preview", content=body, headers=headers)
    headers["X-Preview-Token"] = result.json()["preview_token"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.post(root + "/commit", content=body, headers=headers), range(2)))
    assert all(response.status_code == 200 for response in responses)
    assert {response.json()["status"] for response in responses} == {"committed", "already_committed"}
    with seeded_database.connect() as conn:
        assert len(conn.execute(select(models.catalogue_items).where(models.catalogue_items.c.merchant_id == "bakery", models.catalogue_items.c.id == "parallel-item")).all()) == 1


def test_concurrent_overlapping_previews_require_revalidation(client, seeded_database):
    root = "/api/v1/merchants/bakery/imports/transaction-lines"
    header = "order_id,line_id,occurred_at,customer_id,item_id,quantity,unit_price_paise,unit_cost_paise\n"
    shared = "190011,1,2026-11-01T10:30:00+05:30,,coffee,1,6500,2000\n"
    bodies = [header + shared + f"{order},1,2026-11-01T10:30:00+05:30,,coffee,1,6500,2000\n" for order in (190012, 190013)]
    tokens = [client.post(root + "/preview", content=body, headers={"Content-Type": "text/csv"}).json()["preview_token"] for body in bodies]
    def commit(index):
        return client.post(root + "/commit", content=bodies[index], headers={"Content-Type": "text/csv", "X-Preview-Token": tokens[index]})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(commit, range(2)))
    assert sorted(response.status_code for response in responses) == [200, 409]
    rejected = responses.index(next(response for response in responses if response.status_code == 409))
    retry, _ = submit(client, "transaction-lines", bodies[rejected])
    assert retry.status_code == 200, retry.text
    with seeded_database.connect() as conn:
        assert len(conn.execute(select(models.transactions.c.id).where(models.transactions.c.merchant_id == "bakery", models.transactions.c.id.in_([190011, 190012, 190013]))).all()) == 3


def test_commit_only_valid_complete_orders(client, seeded_database):
    body = ("order_id,line_id,occurred_at,customer_id,item_id,quantity,unit_price_paise,unit_cost_paise\n"
            "190021,1,2026-11-01T10:30:00+05:30,,coffee,1,6500,\n"
            "190022,1,2026-11-01T10:30:00+05:30,,coffee,1,6500,2000\n"
            "190022,2,2026-11-01T10:30:00+05:30,,missing-item,1,1000,\n")
    result, _ = submit(client, "transaction-lines", body)
    assert result.status_code == 200, result.text
    with seeded_database.connect() as conn:
        ids = set(conn.scalars(select(models.transactions.c.id).where(models.transactions.c.merchant_id == "bakery", models.transactions.c.id.in_([190021, 190022]))))
    assert ids == {190021}
