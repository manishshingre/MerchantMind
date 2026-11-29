"""Demo-only, preview-confirmed CSV commits."""
import csv
import hashlib
import io
import json
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from sqlalchemy import false, insert, select
from sqlalchemy.dialects.postgresql import insert as pg_insert

from . import models
from .demo import Database, require_demo_mode
from .import_preview import ImportType, MAX_BYTES, preview, preview_token
from .profiles import find_merchant, load_profile, record_profile

router = APIRouter(prefix="/api/v1", tags=["CSV import commit"], dependencies=[Depends(require_demo_mode)])


@router.post("/merchants/{merchant_id}/imports/{kind}/commit")
async def commit_import(merchant_id: str, kind: ImportType, request: Request, db: Database,
                        x_preview_token: str = Header(), version: str = "1"):
    if version != "1":
        raise HTTPException(404, "Template version not found.")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "text/csv":
        raise HTTPException(415, "Send CSV bytes with Content-Type: text/csv.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "CSV exceeds the size limit.")
        body.extend(chunk)
    raw = bytes(body)
    raw_hash = hashlib.sha256(raw).hexdigest()
    fingerprint = hashlib.sha256(kind.encode() + b"\0" + version.encode() + b"\0" + raw).hexdigest()
    if not x_preview_token.startswith(raw_hash + ":"):
        raise HTTPException(409, "Preview this exact file before committing.")
    with db.begin() as connection:
        merchant = find_merchant(connection, merchant_id, write=True)
        original = preview(kind, raw, connection, merchant_id)
        # Identical files can be replayed after their first commit, even though preview statuses changed.
        prior = connection.execute(select(models.import_commits).where(models.import_commits.c.merchant_id == merchant_id,
            models.import_commits.c.fingerprint == fingerprint)).mappings().one_or_none()
        if prior:
            return {"status": "already_committed", "counts": prior["counts"], "fingerprint": fingerprint}
        if preview_token(kind, merchant_id, raw, original, connection) != x_preview_token:
            raise HTTPException(409, "Data changed since preview. Preview the file again.")
        accepted = {entry["row"] for entry in original["rows"] if entry["status"] not in ("rejected", "conflict")}
        if not accepted:
            raise HTTPException(422, "No valid rows are available to commit. Review errors and conflicts.")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        entries = []
        for row in reader:
            if reader.line_num in accepted:
                entries.append(row)
        counts = original["summary"]["status_counts"]
        keys = []
        if kind == "catalogue":
            for row in entries:
                row = {k: v.strip() for k, v in row.items()}
                values = dict(merchant_id=merchant_id, id=row["item_id"], name=row["name"], kind=row["kind"],
                              price_paise=int(row["price_paise"]), cost_paise=int(row["cost_paise"]) if row["cost_paise"] else None)
                stmt = pg_insert(models.catalogue_items).values(**values)
                connection.execute(stmt.on_conflict_do_update(index_elements=list(models.catalogue_items.primary_key.columns),
                    set_={key: stmt.excluded[key] for key in ("name", "kind", "price_paise", "cost_paise")}))
                keys.append(row["item_id"])
            current = load_profile(connection, merchant)
            if current.version and any(status in counts for status in ("new", "update")):
                from .profile_schemas import BusinessProfile
                catalogue = connection.execute(select(models.catalogue_items).where(models.catalogue_items.c.merchant_id == merchant_id).order_by(models.catalogue_items.c.name)).mappings().all()
                record_profile(connection, BusinessProfile.model_validate({**current.model_dump(), "version": current.version + 1, "catalogue": catalogue}))
        elif kind == "transaction-lines":
            grouped = {}
            for row in entries:
                row = {k: v.strip() for k, v in row.items()}
                grouped.setdefault(int(row["order_id"]), []).append(row)
            for order_id, lines in grouped.items():
                first = lines[0]
                if first["customer_id"] and not connection.scalar(select(models.customers.c.id).where(models.customers.c.merchant_id == merchant_id, models.customers.c.id == first["customer_id"])):
                    raise HTTPException(409, "Import the identified customer before this order.")
                existing = connection.scalar(select(models.transactions.c.id).where(models.transactions.c.merchant_id == merchant_id, models.transactions.c.id == order_id))
                if existing is None:
                    connection.execute(insert(models.transactions).values(merchant_id=merchant_id, id=order_id,
                        customer_id=first["customer_id"] or None, occurred_at=datetime.fromisoformat(first["occurred_at"]).astimezone(timezone.utc)))
                    connection.execute(insert(models.transaction_items), [dict(merchant_id=merchant_id, transaction_id=order_id,
                        line_number=int(row["line_id"]), item_id=row["item_id"], quantity=int(row["quantity"]),
                        unit_price_paise=int(row["unit_price_paise"]), unit_cost_paise=int(row["unit_cost_paise"]) if row["unit_cost_paise"] else None) for row in lines])
                keys.extend(f"{order_id}:{row['line_id']}" for row in lines)
            from .campaign_workflow import refresh_observed_results
            refresh_observed_results(connection, merchant_id)
        else:
            for row in entries:
                row = {k: v.strip() for k, v in row.items()}
                effective = datetime.fromisoformat(row["effective_at"]).astimezone(timezone.utc)
                consent = row["consent"].lower() == "true"
                if len(row["evidence_reference"]) > 256:
                    raise HTTPException(422, "Evidence reference exceeds 256 characters.")
                customer = models.customers
                # Channel-level opt-ins cannot safely authorize the legacy channel-less delivery flag.
                # Preserve an existing opt-in unless a newer opt-out revokes it; new customers default out.
                stmt = pg_insert(customer).values(merchant_id=merchant_id, id=row["customer_id"], marketing_consent=False, consent_recorded_at=effective)
                connection.execute(stmt.on_conflict_do_update(index_elements=list(customer.primary_key.columns),
                    set_={"marketing_consent": False, "consent_recorded_at": stmt.excluded.consent_recorded_at},
                    where=(stmt.excluded.consent_recorded_at >= customer.c.consent_recorded_at) if not consent else false()))
                table = models.consent_channels
                stmt = pg_insert(table).values(merchant_id=merchant_id, customer_id=row["customer_id"], channel=row["channel"].lower(),
                    consent=consent, effective_at=effective, evidence_reference=row["evidence_reference"])
                connection.execute(stmt.on_conflict_do_update(index_elements=list(table.primary_key.columns),
                    set_={k: stmt.excluded[k] for k in ("consent", "effective_at", "evidence_reference")},
                    where=(stmt.excluded.effective_at > table.c.effective_at) | ((stmt.excluded.effective_at == table.c.effective_at) & (~stmt.excluded.consent))))
                keys.append(f"{row['customer_id']}:{row['channel'].lower()}")
        connection.execute(insert(models.import_commits).values(merchant_id=merchant_id, fingerprint=fingerprint, kind=kind,
            version=version, actor="demo-operator", source_keys=keys, counts=counts, committed_at=datetime.now(timezone.utc)))
        return {"status": "committed", "counts": counts, "fingerprint": fingerprint}
