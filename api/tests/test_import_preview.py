import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from merchantmind import config, models
from merchantmind.database import get_engine
from merchantmind.main import app


@pytest.fixture
def client(seeded_database, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    monkeypatch.setitem(app.dependency_overrides, get_engine, lambda: seeded_database)
    with TestClient(app) as value:
        yield value
    app.dependency_overrides.clear()


def send(client, kind, body, merchant="bakery"):
    return client.post(f"/api/v1/merchants/{merchant}/imports/{kind}/preview?version=1", content=body, headers={"Content-Type": "text/csv"})


def test_versioned_samples_preview_without_writes(client, seeded_database):
    tables = (models.catalogue_items, models.customers, models.transactions, models.transaction_items)
    with seeded_database.connect() as conn:
        before = [conn.scalar(select(func.count()).select_from(table)) for table in tables]
    listed = client.get("/api/v1/import-templates").json()["templates"]
    assert {item["type"] for item in listed} == {"catalogue", "transaction-lines", "customer-consent"}
    for entry in listed:
        blank = client.get(entry["template_url"])
        assert blank.status_code == 200 and len(blank.text.strip().splitlines()) == 1
        sample = client.get(entry["sample_url"])
        assert sample.status_code == 200
        result = send(client, entry["type"], sample.content)
        assert result.status_code == 200, result.text
        assert result.json()["summary"]["accepted_rows"] > 0
        assert result.json()["errors"] == []
    with seeded_database.connect() as conn:
        assert before == [conn.scalar(select(func.count()).select_from(table)) for table in tables]
    assert client.get("/api/v1/import-templates/catalogue/2").status_code == 404
    assert send(client, "catalogue", "item_id\nx\n", merchant="missing").status_code == 404


def test_invalid_transaction_line_rejects_whole_order_and_reports_totals(client):
    csv = ("order_id,line_id,occurred_at,customer_id,item_id,quantity,unit_price_paise,unit_cost_paise\n"
           "900001,1,2026-11-01T10:30:00+05:30,,croissant,2,9000,3500\n"
           "900001,2,2026-11-01T10:30:00+05:30,,unknown,1,6500,\n"
           "900002,1,2026-11-01T10:30:00+05:30,,coffee,1,6500,\n")
    result = send(client, "transaction-lines", csv).json()
    assert result["summary"]["accepted_orders"] == 1
    assert result["summary"]["rejected_orders"] == 1
    assert result["summary"]["accepted_sales_paise"] == 6500
    assert result["summary"]["rejected_sales_paise_known"] == 24500
    assert [(row["row"], row["status"]) for row in result["rows"]] == [(2, "rejected"), (3, "rejected"), (4, "new")]
    assert any(error["row"] == 3 and error["field"] == "item_id" for error in result["errors"])
    assert result["coverage"]["first_sale_at"] == "2026-11-01T05:00:00+00:00"
    assert any("cost" in item for item in result["prerequisites"])


def test_duplicate_keys_conflicting_order_and_invalid_values(client):
    header = "order_id,line_id,occurred_at,customer_id,item_id,quantity,unit_price_paise,unit_cost_paise\n"
    body = (header + "900001,1,2026-11-01T10:30:00+05:30,,coffee,1,5000,\n"
            "900001,1,2026-11-01T11:30:00+05:30,,coffee,1,-5,\n"
            "900002,1,2026-11-01T11:30:00,,coffee,1,5.00,\n")
    result = send(client, "transaction-lines", body).json()
    fields = {(error["row"], error["field"]) for error in result["errors"]}
    assert {(2, "key"), (3, "key"), (2, "order_id"), (3, "order_id"), (3, "unit_price_paise"), (4, "occurred_at"), (4, "unit_price_paise")} <= fields
    assert result["summary"]["rejected_orders"] == 2


def test_existing_catalogue_consent_and_headers(client):
    header = "item_id,name,kind,price_paise,cost_paise\n"
    result = send(client, "catalogue", header + "croissant,Butter croissant,product,9000,3500\ncroissant,Other,product,100,10\n").json()
    assert result["summary"]["rejected_rows"] == 2
    result = send(client, "catalogue", "item_id,name\nx,X\n").json()
    assert result["errors"][0]["row"] == 1 and result["errors"][0]["field"] == "header"
    invalid = "customer_id,channel,consent,effective_at,evidence_reference\nx,pigeon,yes,2026-01-01,\n"
    result = send(client, "customer-consent", invalid).json()
    assert {e["field"] for e in result["errors"]} >= {"channel", "consent", "effective_at", "evidence_reference"}


def test_existing_order_duplicate_and_conflict_are_classified_as_a_unit(client, seeded_database):
    with seeded_database.connect() as conn:
        order = conn.execute(select(models.transactions).where(models.transactions.c.merchant_id == "bakery").limit(1)).mappings().one()
        lines = conn.execute(select(models.transaction_items).where(models.transaction_items.c.merchant_id == "bakery", models.transaction_items.c.transaction_id == order["id"]).order_by(models.transaction_items.c.line_number)).mappings().all()
    header = "order_id,line_id,occurred_at,customer_id,item_id,quantity,unit_price_paise,unit_cost_paise\n"
    def csv(price_change=0):
        return header + "".join(f"{order['id']},{row['line_number']},{order['occurred_at'].isoformat()},{order['customer_id'] or ''},{row['item_id']},{row['quantity']},{row['unit_price_paise'] + (price_change if index == 0 else 0)},{row['unit_cost_paise']}\n" for index, row in enumerate(lines))
    duplicate = send(client, "transaction-lines", csv()).json()
    assert all(row["status"] == "duplicate" for row in duplicate["rows"])
    conflict = send(client, "transaction-lines", csv(1)).json()
    assert all(row["status"] == "conflict" and row["reason"] for row in conflict["rows"])
    assert conflict["summary"]["conflict_orders"] == 1


def test_bounds_content_type_and_demo_mode(client, monkeypatch):
    from merchantmind import import_preview
    monkeypatch.setattr(import_preview, "MAX_ROWS", 1)
    body = "item_id,name,kind,price_paise,cost_paise\na,A,product,5,\nb,B,product,5,\n"
    assert send(client, "catalogue", body).status_code == 413
    monkeypatch.setattr(import_preview, "MAX_BYTES", 10)
    assert send(client, "catalogue", body).status_code == 413
    assert client.post("/api/v1/merchants/bakery/imports/catalogue/preview", content="x").status_code == 415
    monkeypatch.setattr(config, "DEMO_MODE", False)
    assert client.get("/api/v1/import-templates").status_code == 404
