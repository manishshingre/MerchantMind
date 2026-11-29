"""Watch the demo CSV exports and apply stable, validated changes atomically."""
import csv
import hashlib
import io
import logging
import os
import threading
from datetime import datetime, time, timezone
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import Column, DateTime, MetaData, String, Table, select
from sqlalchemy.dialects.postgresql import insert

from . import models
from .database import engine
from .demo import Database, require_demo_mode
from .profiles import find_merchant, load_profile, record_profile

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_demo_mode)])
state = Table("csv_sync_state", MetaData(),
    Column("merchant_id", String, primary_key=True), Column("resource", String, primary_key=True),
    Column("digest", String), Column("synced_at", DateTime(timezone=True)))
RESOURCES = {name: getattr(models, name) for name in (
    "customers", "catalogue_items", "operating_hours", "transactions", "transaction_items", "stock_observations")}
errors: dict[str, str] = {}


def parse_file(raw: bytes, merchant: str, table):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    columns = {c.name: c for c in table.columns}
    required = {c.name for c in table.columns if not c.nullable and c.default is None and c.server_default is None}
    if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)) or not required <= set(reader.fieldnames) or set(reader.fieldnames) - columns.keys():
        raise ValueError("CSV columns are missing, duplicated, or unrecognized")
    rows, keys = [], set()
    for number, row in enumerate(reader, 2):
        if None in row or any(v is None for v in row.values()) or row.get("merchant_id") != merchant:
            raise ValueError(f"Invalid row or merchant on line {number}")
        converted = {}
        for key, value in row.items():
            col = columns[key]
            if value == "" and col.nullable:
                converted[key] = None
            elif col.type.python_type is bool:
                if value.lower() not in ("true", "false"):
                    raise ValueError(f"Invalid boolean on line {number}")
                converted[key] = value.lower() == "true"
            elif col.type.python_type is datetime:
                converted[key] = datetime.fromisoformat(value)
                if converted[key].tzinfo is None:
                    raise ValueError(f"Timestamp needs a timezone on line {number}")
            elif col.type.python_type is time:
                converted[key] = time.fromisoformat(value)
            elif col.type.python_type is int:
                converted[key] = int(value)
            else:
                converted[key] = value
        pk = tuple(converted[c.name] for c in table.primary_key)
        if pk in keys:
            raise ValueError(f"Duplicate key on line {number}")
        keys.add(pk)
        rows.append(converted)
    return rows


class CsvSync:
    def __init__(self, directory: Path, db=engine):
        self.directory, self.db, self.seen = directory, db, {}

    def scan(self):
        with self.db.connect() as connection:
            merchants = connection.execute(select(models.merchants.c.id)).scalars().all()
        for merchant in merchants:
            changed = []
            pending = False
            for resource, table in RESOURCES.items():
                path = self.directory / f"{merchant}_{resource}.csv"
                if not path.is_file() or path.is_symlink():
                    continue
                raw = path.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                key = (merchant, resource)
                with self.db.begin() as connection:
                    previous = connection.execute(select(state).where(state.c.merchant_id == merchant, state.c.resource == resource)).mappings().one_or_none()
                    if previous is None:
                        connection.execute(insert(state).values(merchant_id=merchant, resource=resource, digest=digest).on_conflict_do_nothing())
                        self.seen[key] = digest
                        continue
                if previous["digest"] != digest and self.seen.get(key) == digest:
                    changed.append((resource, table, raw, digest))
                elif previous["digest"] != digest:
                    pending = True
                self.seen[key] = digest
            if pending or not changed:
                continue
            try:
                parsed = [(name, table, parse_file(raw, merchant, table), digest) for name, table, raw, digest in changed]
                with self.db.begin() as connection:
                    merchant_row = find_merchant(connection, merchant, write=True)
                    profile = load_profile(connection, merchant_row)
                    for name, table, rows, digest in parsed:
                        if rows:
                            stmt = insert(table)
                            updates = {col.name: stmt.excluded[col.name] for col in table.columns if not col.primary_key and col.name in rows[0]}
                            if name == "customers":
                                # A replay must not reverse a later opt-out. Opt-out wins ties.
                                newer = stmt.excluded.consent_recorded_at > table.c.consent_recorded_at
                                tied_opt_out = (stmt.excluded.consent_recorded_at == table.c.consent_recorded_at) & (~stmt.excluded.marketing_consent)
                                statement = stmt.on_conflict_do_update(index_elements=list(table.primary_key.columns), set_=updates, where=newer | tied_opt_out)
                            else:
                                statement = stmt.on_conflict_do_update(index_elements=list(table.primary_key.columns), set_=updates)
                            connection.execute(statement, rows)
                        connection.execute(state.update().where(state.c.merchant_id == merchant, state.c.resource == name).values(digest=digest, synced_at=datetime.now(timezone.utc)))
                    names = {name for name, *_ in parsed}
                    if names & {"transactions", "transaction_items"}:
                        from .campaign_workflow import refresh_observed_results
                        refresh_observed_results(connection, merchant)
                    if profile.version and names & {"catalogue_items", "operating_hours"}:
                        updates = {"version": profile.version + 1}
                        if "catalogue_items" in names:
                            updates["catalogue"] = connection.execute(select(models.catalogue_items).where(models.catalogue_items.c.merchant_id == merchant).order_by(models.catalogue_items.c.name)).mappings().all()
                        if "operating_hours" in names:
                            updates["operating_hours"] = connection.execute(select(models.operating_hours).where(models.operating_hours.c.merchant_id == merchant).order_by(models.operating_hours.c.weekday)).mappings().all()
                        from .profile_schemas import BusinessProfile
                        record_profile(connection, BusinessProfile.model_validate({**profile.model_dump(), **updates}))
                errors.pop(merchant, None)
            except Exception as exc:
                log.warning("CSV sync failed for %s: %s", merchant, type(exc).__name__)
                errors[merchant] = "CSV update rejected. Check its columns, values and references."


@router.get("/merchants/{merchant_id}/csv-sync")
def csv_status(merchant_id: str, db: Database):
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        rows = connection.execute(select(state.c.resource, state.c.synced_at).where(state.c.merchant_id == merchant_id)).mappings().all()
    return {"enabled": bool(os.getenv("CSV_SYNC_DIR")), "files": [dict(row) for row in rows], "error": errors.get(merchant_id)}


def start_sync():
    stop = threading.Event()
    directory = os.getenv("CSV_SYNC_DIR")
    if not directory:
        return stop, None
    sync = CsvSync(Path(directory))
    def run():
        while not stop.is_set():
            try:
                sync.scan()
            except Exception:
                log.exception("CSV sync scan failed")
            stop.wait(3)
    worker = threading.Thread(target=run, name="csv-sync", daemon=True)
    worker.start()
    return stop, worker
