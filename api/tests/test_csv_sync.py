from sqlalchemy import select

from merchantmind import models
from merchantmind.csv_sync import CsvSync, errors
from merchantmind.profiles import find_merchant, load_profile, record_profile


def test_csv_changes_sync_and_invalid_batch_rolls_back(seeded_database, tmp_path):
    path = tmp_path / "bakery_customers.csv"
    path.write_text("merchant_id,id,marketing_consent,consent_recorded_at\nbakery,customer-001,False,2026-01-01T00:00:00+00:00\n")
    sync = CsvSync(tmp_path, seeded_database)
    sync.scan()  # first encounter establishes a baseline
    path.write_text("merchant_id,id,marketing_consent,consent_recorded_at\nbakery,customer-001,True,2030-01-01T00:00:00+00:00\n")
    sync.scan()
    sync.scan()
    with seeded_database.connect() as conn:
        assert conn.execute(select(models.customers.c.marketing_consent).where(models.customers.c.merchant_id == "bakery", models.customers.c.id == "customer-001")).scalar_one() is True
    # A new worker still notices edits made while it was stopped.
    path.write_text("merchant_id,id,marketing_consent,consent_recorded_at\nbakery,customer-001,False,2031-01-01T00:00:00+00:00\n")
    bad = tmp_path / "bakery_transactions.csv"
    bad.write_text("merchant_id,id,customer_id,occurred_at\nbakery,1,missing,2026-01-01T00:00:00+00:00\n")
    sync = CsvSync(tmp_path, seeded_database)
    sync.scan()  # new file baseline; existing file pending
    # Modify the second file after baseline so it participates in the batch.
    bad.write_text("merchant_id,id,customer_id,occurred_at\nbakery,1,missing,2026-01-02T00:00:00+00:00\n")
    sync.scan()
    sync.scan()
    assert "bakery" in errors
    with seeded_database.connect() as conn:
        assert conn.execute(select(models.customers.c.marketing_consent).where(models.customers.c.merchant_id == "bakery", models.customers.c.id == "customer-001")).scalar_one() is True
    errors.clear()


def test_catalogue_sync_updates_saved_profile(seeded_database, tmp_path):
    with seeded_database.begin() as conn:
        profile = load_profile(conn, find_merchant(conn, "bakery", write=True))
        record_profile(conn, profile.model_copy(update={"version": 1}))
    path = tmp_path / "bakery_catalogue_items.csv"
    header = "merchant_id,kind,id,name,price_paise,cost_paise\n"
    path.write_text(header + "bakery,product,croissant,Butter croissant,9000,3500\n")
    sync = CsvSync(tmp_path, seeded_database)
    sync.scan()
    path.write_text(header + "bakery,product,croissant,Butter croissant,10000,3500\n")
    sync.scan()
    sync.scan()
    with seeded_database.connect() as conn:
        updated = load_profile(conn, find_merchant(conn, "bakery"))
    assert updated.version == 2
    assert next(item.price_paise for item in updated.catalogue if item.id == "croissant") == 10000


def test_consent_replay_does_not_reverse_newer_or_tied_opt_out(seeded_database, tmp_path):
    path = tmp_path / "bakery_customers.csv"
    header = "merchant_id,id,marketing_consent,consent_recorded_at\n"
    path.write_text(header + "bakery,customer-001,False,2026-01-01T00:00:00+00:00\n")
    sync = CsvSync(tmp_path, seeded_database)
    sync.scan()
    path.write_text(header + "bakery,customer-001,False,2030-01-01T00:00:00+00:00\n")
    sync.scan(); sync.scan()
    for timestamp in ("2029-01-01T00:00:00+00:00", "2030-01-01T00:00:00+00:00"):
        path.write_text(header + f"bakery,customer-001,True,{timestamp}\n")
        sync.scan(); sync.scan()
        with seeded_database.connect() as conn:
            row = conn.execute(select(models.customers).where(models.customers.c.merchant_id == "bakery", models.customers.c.id == "customer-001")).mappings().one()
            assert row["marketing_consent"] is False
