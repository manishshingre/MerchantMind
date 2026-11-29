"""Bounded, read-only previews for versioned merchant CSV templates."""
import csv
import io
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy import select

from . import models
from .demo import Database, require_demo_mode
from .profiles import find_merchant

router = APIRouter(prefix="/api/v1", tags=["CSV import preview"], dependencies=[Depends(require_demo_mode)])
MAX_BYTES = 1_048_576
MAX_ROWS = 10_000
TEMPLATES = {
    "catalogue": ("catalogue-v1.csv", ("item_id", "name", "kind", "price_paise", "cost_paise")),
    "transaction-lines": ("transaction-lines-v1.csv", ("order_id", "line_id", "occurred_at", "customer_id", "item_id", "quantity", "unit_price_paise", "unit_cost_paise")),
    "customer-consent": ("customer-consent-v1.csv", ("customer_id", "channel", "consent", "effective_at", "evidence_reference")),
}
ImportType = Literal["catalogue", "transaction-lines", "customer-consent"]


@router.get("/import-templates")
def list_templates():
    return {"templates": [{"type": name, "version": "1", "columns": list(columns),
            "template_url": f"/api/v1/import-templates/{name}/1?sample=false",
            "sample_url": f"/api/v1/import-templates/{name}/1"} for name, (_, columns) in TEMPLATES.items()]}


@router.get("/import-templates/{kind}/{version}")
def template(kind: ImportType, version: str, sample: bool = True):
    if version != "1":
        raise HTTPException(404, "Template version not found.")
    filename = TEMPLATES[kind][0]
    content = ((Path(__file__).parent / "import_templates" / filename).read_text(encoding="utf-8")
               if sample else ",".join(TEMPLATES[kind][1]) + "\n")
    return Response(content, media_type="text/csv", headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def parse_int(value, field, row, errors, *, minimum=0, optional=False):
    if value == "" and optional:
        return None
    if not value.isascii() or not value.isdigit():
        errors.append({"row": row, "field": field, "message": "Use a whole number in paise." if "paise" in field else "Use a whole number."})
        return None
    if len(value) > 10:
        errors.append({"row": row, "field": field, "message": "Number is too large."})
        return None
    number = int(value)
    if number < minimum or number > 2_147_483_647:
        errors.append({"row": row, "field": field, "message": f"Must be between {minimum} and 2147483647."})
        return None
    return number


def parse_time(value, field, row, errors):
    try:
        result = datetime.fromisoformat(value)
        if result.tzinfo is None or result.utcoffset() is None:
            raise ValueError
        return result.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        errors.append({"row": row, "field": field, "message": "Use an ISO timestamp with a UTC offset."})
        return None


def preview(kind, raw, connection, merchant_id):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must be UTF-8 encoded.")
    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        headers = next(reader, [])
        expected = TEMPLATES[kind][1]
        if len(headers) != len(set(headers)) or set(headers) != set(expected):
            return {"template": kind, "version": "1", "errors": [{"row": 1, "field": "header", "message": "Use the exact template columns.", "expected": list(expected)}],
                    "summary": {"total_rows": 0, "accepted_rows": 0, "rejected_rows": 0}, "rows": [], "coverage": {}, "prerequisites": []}
        raw_rows = []
        for values in reader:
            if len(raw_rows) >= MAX_ROWS:
                raise HTTPException(413, f"CSV exceeds {MAX_ROWS} data rows.")
            raw_rows.append((reader.line_num, values))
    except csv.Error:
        raise HTTPException(422, "Malformed CSV quoting or row format.")
    errors, rows = [], []
    catalogue = {r.id: r for r in connection.execute(select(models.catalogue_items).where(models.catalogue_items.c.merchant_id == merchant_id)).mappings()}
    customers = {r.id: r for r in connection.execute(select(models.customers).where(models.customers.c.merchant_id == merchant_id)).mappings()}
    order_ids = set()
    for line, values in raw_rows:
        if len(values) != len(headers):
            errors.append({"row": line, "field": "row", "message": "Column count does not match the header."})
        data = {k: (values[i].strip() if i < len(values) else "") for i, k in enumerate(headers)}
        required = {"catalogue": ("item_id", "name", "kind"), "transaction-lines": ("order_id", "line_id", "occurred_at", "item_id"),
                    "customer-consent": ("customer_id", "channel", "consent", "effective_at", "evidence_reference")}[kind]
        for field in required:
            if not data[field]:
                errors.append({"row": line, "field": field, "message": "Required value is missing."})
        for field in ("item_id", "customer_id"):
            if field in data and len(data[field]) > 64:
                errors.append({"row": line, "field": field, "message": "Maximum length is 64 characters."})
        if kind == "catalogue":
            if len(data["name"]) > 120:
                errors.append({"row": line, "field": "name", "message": "Maximum length is 120 characters."})
            if data["kind"] not in ("product", "service"):
                errors.append({"row": line, "field": "kind", "message": "Use product or service."})
            for field in ("price_paise", "cost_paise"):
                data[field] = parse_int(data[field], field, line, errors, optional=field == "cost_paise")
            key = data["item_id"]
        elif kind == "transaction-lines":
            for field in ("order_id", "line_id", "quantity", "unit_price_paise", "unit_cost_paise"):
                data[field] = parse_int(data[field], field, line, errors, minimum=1 if field in ("order_id", "line_id", "quantity") else 0, optional=field == "unit_cost_paise")
            data["occurred_at"] = parse_time(data["occurred_at"], "occurred_at", line, errors)
            if data["item_id"] and data["item_id"] not in catalogue:
                errors.append({"row": line, "field": "item_id", "message": "Item not found in this merchant's catalogue; import the catalogue first."})
            key = (data["order_id"], data["line_id"]) if data["order_id"] is not None and data["line_id"] is not None else None
            if data["order_id"] is not None:
                order_ids.add(data["order_id"])
        else:
            data["effective_at"] = parse_time(data["effective_at"], "effective_at", line, errors)
            if data["consent"].lower() not in ("true", "false"):
                errors.append({"row": line, "field": "consent", "message": "Use true or false."})
            else:
                data["consent"] = data["consent"].lower() == "true"
            if data["channel"].lower() not in ("sms", "email", "whatsapp"):
                errors.append({"row": line, "field": "channel", "message": "Use sms, email, or whatsapp."})
            data["channel"] = data["channel"].lower()
            key = (data["customer_id"], data["channel"])
        rows.append({"row": line, "data": data, "key": key})

    seen = defaultdict(list)
    for entry in rows:
        if entry["key"]:
            seen[entry["key"]].append(entry["row"])
    for occurrences in seen.values():
        if len(occurrences) > 1:
            for line in occurrences:
                errors.append({"row": line, "field": "key", "message": "Duplicate key in this file."})

    existing_orders = {r.id: r for r in connection.execute(select(models.transactions).where(models.transactions.c.merchant_id == merchant_id, models.transactions.c.id.in_(order_ids))).mappings()}
    existing_lines = {(r.transaction_id, r.line_number): r for r in connection.execute(select(models.transaction_items).where(models.transaction_items.c.merchant_id == merchant_id, models.transaction_items.c.transaction_id.in_(order_ids))).mappings()}
    groups = defaultdict(list)
    if kind == "transaction-lines":
        for entry in rows:
            if entry["data"].get("order_id") is not None:
                groups[entry["data"]["order_id"]].append(entry)
        for order_id, entries in groups.items():
            if len({(e["data"]["occurred_at"], e["data"]["customer_id"]) for e in entries}) > 1:
                for entry in entries:
                    errors.append({"row": entry["row"], "field": "order_id", "message": "Order lines have conflicting timestamps or customer IDs."})
    invalid = {e["row"] for e in errors}
    rejected_orders = {order for order, entries in groups.items() if any(e["row"] in invalid for e in entries)}
    for order in rejected_orders:
        for entry in groups[order]:
            if entry["row"] not in invalid:
                errors.append({"row": entry["row"], "field": "order_id", "message": "Another line in this order was rejected."})
                invalid.add(entry["row"])

    prerequisites = set()
    for entry in rows:
        data = entry["data"]
        if entry["row"] in invalid:
            entry["status"] = "rejected"
        elif kind == "catalogue":
            old = catalogue.get(data["item_id"])
            entry["status"] = "new" if old is None else "unchanged" if (old.name, old.kind, old.price_paise, old.cost_paise) == (data["name"], data["kind"], data["price_paise"], data["cost_paise"]) else "update"
        elif kind == "transaction-lines":
            old = existing_orders.get(data["order_id"])
            line = existing_lines.get(entry["key"])
            if old is None:
                entry["status"] = "new"
            elif (old.occurred_at != data["occurred_at"] or (old.customer_id or "") != data["customer_id"] or line is None or
                  (line.item_id, line.quantity, line.unit_price_paise, line.unit_cost_paise) != (data["item_id"], data["quantity"], data["unit_price_paise"], data["unit_cost_paise"])):
                entry["status"] = "conflict"
            else:
                entry["status"] = "duplicate"
            if data["customer_id"] and data["customer_id"] not in customers:
                prerequisites.add("Import unknown customers before committing identified orders.")
        else:
            old = customers.get(data["customer_id"])
            entry["status"] = "new" if old is None else "conflict" if data["effective_at"] <= old.consent_recorded_at else "update"
    if kind == "transaction-lines":
        for order_id, entries in groups.items():
            incoming_keys = {entry["key"] for entry in entries}
            old_keys = {key for key in existing_lines if key[0] == order_id}
            if order_id in existing_orders and incoming_keys != old_keys:
                for entry in entries:
                    if entry["status"] != "rejected":
                        entry["status"] = "conflict"
            if any(e["status"] == "conflict" for e in entries):
                for entry in entries:
                    if entry["status"] != "rejected":
                        entry["status"] = "conflict"
    for entry in rows:
        if entry["status"] == "conflict":
            entry["reason"] = ("Existing order or line differs; review the complete order." if kind == "transaction-lines"
                               else "The current consent record is newer or tied; channel history must be checked.")
    counts = Counter(entry["status"] for entry in rows)
    accepted = [entry for entry in rows if entry["status"] not in ("rejected", "conflict")]
    coverage = {}
    if kind == "transaction-lines":
        dates = [entry["data"]["occurred_at"] for entry in accepted if entry["data"].get("occurred_at")]
        coverage = {"first_sale_at": min(dates).isoformat() if dates else None, "last_sale_at": max(dates).isoformat() if dates else None,
            "matched_item_rows": sum(entry["data"]["item_id"] in catalogue for entry in accepted),
            "known_cost_rows": sum(entry["data"]["unit_cost_paise"] is not None for entry in accepted),
            "catalogue_cost_available_rows": sum(entry["data"]["unit_cost_paise"] is None and catalogue[entry["data"]["item_id"]].cost_paise is not None for entry in accepted),
            "identified_customer_rows": sum(bool(entry["data"]["customer_id"]) for entry in accepted)}
    elif kind == "catalogue":
        coverage = {"known_cost_rows": sum(entry["data"]["cost_paise"] is not None for entry in accepted)}
    else:
        coverage = {"consented_rows": sum(entry["data"]["consent"] is True for entry in accepted)}
    total_paise = sum(entry["data"]["quantity"] * entry["data"]["unit_price_paise"] for entry in accepted) if kind == "transaction-lines" else None
    rejected_total = sum(entry["data"]["quantity"] * entry["data"]["unit_price_paise"] for entry in rows
        if entry["status"] in ("rejected", "conflict") and entry["data"].get("quantity") is not None
        and entry["data"].get("unit_price_paise") is not None) if kind == "transaction-lines" else None
    return {"template": kind, "version": "1", "errors": sorted(errors, key=lambda e: (e["row"], e["field"])),
            "summary": {"total_rows": len(rows), "accepted_rows": len(accepted), "rejected_rows": counts["rejected"],
                "conflict_rows": counts["conflict"], "status_counts": dict(counts),
                "accepted_orders": len({e["data"]["order_id"] for e in accepted}) if kind == "transaction-lines" else None,
                "rejected_orders": len(rejected_orders) if kind == "transaction-lines" else None, "accepted_sales_paise": total_paise,
                "conflict_orders": sum(any(e["status"] == "conflict" for e in entries) for entries in groups.values()) if kind == "transaction-lines" else None,
                "rejected_sales_paise_known": rejected_total},
            "rows": [{"row": entry["row"], "status": entry["status"], **({"reason": entry["reason"]} if "reason" in entry else {})} for entry in rows], "coverage": coverage, "prerequisites": sorted(prerequisites)}


@router.post("/merchants/{merchant_id}/imports/{kind}/preview")
async def preview_upload(merchant_id: str, kind: ImportType, request: Request, db: Database, version: str = "1"):
    if version != "1":
        raise HTTPException(404, "Template version not found.")
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "text/csv":
        raise HTTPException(415, "Send CSV bytes with Content-Type: text/csv.")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, f"CSV exceeds {MAX_BYTES} bytes.")
        body.extend(chunk)
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        result = preview(kind, bytes(body), connection, merchant_id)
        result["preview_token"] = preview_token(kind, merchant_id, bytes(body), result, connection)
        return result


def preview_token(kind, merchant_id, raw, result, connection):
    raw_digest = hashlib.sha256(raw).hexdigest()
    state = json.dumps(result, sort_keys=True, separators=(",", ":"), default=str)
    tables = (models.catalogue_items, models.customers, models.transactions, models.transaction_items, models.consent_channels)
    snapshot = []
    for table in tables:
        values = [dict(row) for row in connection.execute(select(table).where(table.c.merchant_id == merchant_id)).mappings()]
        snapshot.append(sorted(json.dumps(row, sort_keys=True, default=str) for row in values))
    digest = hashlib.sha256((merchant_id + kind + raw_digest + state + json.dumps(snapshot)).encode()).hexdigest()
    return raw_digest + ":" + digest
