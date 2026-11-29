from collections import defaultdict
from datetime import UTC
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import DateTime, cast, delete, select, update
from sqlalchemy.engine import Connection, Engine

from . import config, models
from .database import get_engine


def require_demo_mode() -> None:
    if not config.DEMO_MODE:
        raise HTTPException(status_code=404, detail="Demo routes are disabled")


router = APIRouter(
    prefix="/api/v1/demo/merchants", tags=["demo"], dependencies=[Depends(require_demo_mode)]
)
Database = Annotated[Engine, Depends(get_engine)]


class DemoClock(BaseModel):
    as_of: AwareDatetime
    available_through: AwareDatetime


class DemoMerchant(DemoClock):
    id: str
    name: str
    timezone: str


class AdvanceClock(BaseModel):
    as_of: AwareDatetime


class ResetDemo(BaseModel):
    confirm: Literal[True]


class TransactionItem(BaseModel):
    line_number: int
    item_id: str
    quantity: int
    unit_price_paise: int
    unit_cost_paise: int | None


class Transaction(BaseModel):
    id: int
    customer_id: str | None
    occurred_at: AwareDatetime
    items: list[TransactionItem]


class StockObservation(BaseModel):
    item_id: str
    observed_at: AwareDatetime
    quantity_on_hand: int
    sell_by_at: AwareDatetime | None = None
    markdown_ends_at: AwareDatetime | None = None
    merchant_confirmed: bool


def get_clock(connection: Connection, merchant_id: str, *, lock: bool = False) -> DemoClock:
    clocks = models.demo_clocks
    statement = select(clocks).where(clocks.c.merchant_id == merchant_id)
    if lock:
        statement = statement.with_for_update()
    row = connection.execute(statement).mappings().one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Demo merchant not found")
    return DemoClock.model_validate(row)


@router.get("")
def list_merchants(db: Database) -> list[DemoMerchant]:
    merchants, clocks = models.merchants, models.demo_clocks
    statement = select(merchants, clocks.c.as_of, clocks.c.available_through).join(
        clocks, merchants.c.id == clocks.c.merchant_id
    ).order_by(merchants.c.id)
    with db.connect() as connection:
        return [DemoMerchant.model_validate(row) for row in connection.execute(statement).mappings()]


@router.get("/{merchant_id}/clock")
def read_clock(merchant_id: str, db: Database) -> DemoClock:
    with db.connect() as connection:
        return get_clock(connection, merchant_id)


@router.post("/{merchant_id}/clock/advance", responses={409: {"description": "Clock cannot rewind"}})
def advance_clock(merchant_id: str, request: AdvanceClock, db: Database) -> DemoClock:
    from .campaign_workflow import process_campaigns
    from .profiles import find_merchant, load_profile

    target = request.as_of.astimezone(UTC)
    clocks = models.demo_clocks
    with db.begin() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id, write=True))
        clock = get_clock(connection, merchant_id, lock=True)
        if target < clock.as_of:
            raise HTTPException(status_code=409, detail="Clock cannot rewind")
        if target > clock.available_through:
            raise HTTPException(status_code=422, detail="Requested time exceeds the demo data window")
        if target != clock.as_of:
            connection.execute(
                update(clocks).where(clocks.c.merchant_id == merchant_id).values(as_of=target)
            )
            offers = models.recommendations
            connection.execute(update(offers).where(
                offers.c.merchant_id == merchant_id, offers.c.status == "pending",
                cast(offers.c.candidate["starts_at"].as_string(), DateTime(timezone=True)) <= target,
            ).values(status="expired"))
        process_campaigns(connection, profile, target)
        return DemoClock(as_of=target, available_through=clock.available_through)


@router.post("/{merchant_id}/reset")
def reset_demo(merchant_id: str, request: ResetDemo, db: Database) -> DemoClock:
    from .profiles import find_merchant
    from .seed import FIXTURES, write_fixture
    from .realistic_demo import REALISTIC_FIXTURES, realistic_rows
    from .seed import write_rows

    fixture = next((fixture for fixture in (*FIXTURES, *REALISTIC_FIXTURES) if fixture.id == merchant_id), None)
    if fixture is None:
        raise HTTPException(404, "Demo fixture not found")
    with db.begin() as connection:
        find_merchant(connection, merchant_id, write=True)
        for table in (
            models.delivery_events, models.assignments, models.campaign_results, models.campaign_observations, models.campaigns,
            models.decisions, models.recommendations, models.opportunities, models.learning, models.offer_posteriors, models.import_commits,
            models.audit_events, models.guardrail_versions, models.profile_versions,
            models.transaction_items, models.transactions, models.stock_observations, models.recorded_waste,
            models.consent_channels, models.customers, models.catalogue_items, models.operating_hours, models.demo_clocks,
        ):
            connection.execute(delete(table).where(table.c.merchant_id == merchant_id))
        if fixture in REALISTIC_FIXTURES:
            write_rows(connection, realistic_rows(fixture))
        else:
            write_fixture(connection, fixture)
        return get_clock(connection, merchant_id)


@router.get("/{merchant_id}/transactions")
def read_transactions(
    merchant_id: str,
    db: Database,
    after: AwareDatetime | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[Transaction]:
    transactions, lines = models.transactions, models.transaction_items
    with db.connect() as connection:
        clock = get_clock(connection, merchant_id)
        statement = select(transactions).where(
            transactions.c.merchant_id == merchant_id,
            transactions.c.occurred_at <= clock.as_of,
        )
        if after is not None:
            statement = statement.where(transactions.c.occurred_at > after)
        orders = connection.execute(
            statement.order_by(transactions.c.occurred_at, transactions.c.id)
            .offset(offset).limit(limit)
        ).mappings().all()
        line_query = select(lines).where(
            lines.c.merchant_id == merchant_id,
            lines.c.transaction_id.in_([order["id"] for order in orders]),
        ).order_by(lines.c.transaction_id, lines.c.line_number)
        items_by_order: dict[int, list[TransactionItem]] = defaultdict(list)
        for row in connection.execute(line_query).mappings():
            items_by_order[row["transaction_id"]].append(TransactionItem.model_validate(row))
        return [
            Transaction(**order, items=items_by_order[order["id"]])
            for order in orders
        ]


@router.get("/{merchant_id}/stock-observations", response_model_exclude_none=True)
def read_stock(merchant_id: str, db: Database) -> list[StockObservation]:
    observations = models.stock_observations
    with db.connect() as connection:
        clock = get_clock(connection, merchant_id)
        statement = select(observations).where(
            observations.c.merchant_id == merchant_id,
            observations.c.observed_at <= clock.as_of,
        ).order_by(observations.c.observed_at, observations.c.item_id)
        return [
            StockObservation.model_validate(row) for row in connection.execute(statement).mappings()
        ]
