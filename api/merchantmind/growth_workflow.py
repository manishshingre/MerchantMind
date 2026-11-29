from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.engine import Connection

from . import models
from .campaign_workflow import (
    ACTIVE, AuditEvent, CampaignDetail, CampaignSnapshot, audit, campaign_detail,
    finish_campaign, process_campaigns, reservation_issues, schedule,
)
from .demo import Database, get_clock, require_demo_mode
from .experiments import Scenario
from .exploration import explore_offers
from .insights import LOOKBACK, read_orders
from .offers import (
    LOW_SAMPLE_PER_ARM, TARGET_PER_ARM, Candidate, Forecast, eligible_customers, generate_candidates,
    guardrail_issues, score, stable_seed, switchback_forecast_size,
)
from .profile_schemas import BasisPoints
from .profiles import find_merchant, load_profile
from .time_slots import customer_assignment_reliable
from .demand_forecast import forecast as get_demand_forecast


router = APIRouter(prefix="/api/v1/merchants", tags=["recommendations and campaigns"], dependencies=[Depends(require_demo_mode)])
IdempotencyKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]


class Recommendation(BaseModel):
    id: str
    version: int
    rank: int
    status: Literal["pending", "approved", "rejected", "expired", "superseded"]
    candidate: Candidate
    forecast: Forecast
    audit: list[AuditEvent] = Field(default_factory=list)


class Inbox(BaseModel):
    opportunity_id: str | None = None
    blocked: list[str] = Field(default_factory=list)
    recommendations: list[Recommendation] = Field(default_factory=list)


class GenerateOffers(BaseModel):
    explore: bool = False


class OfferDecision(BaseModel):
    version: Annotated[int, Field(gt=0)]
    idempotency_key: IdempotencyKey
    action: Literal["approve", "edit", "reject"]
    discount_bps: BasisPoints | None = None
    redemption_cap: Annotated[int, Field(gt=0, le=1_000_000)] | None = None
    scenario: Scenario = "synthetic"

    @model_validator(mode="after")
    def check_edit(self):
        has_edits = self.discount_bps is not None or self.redemption_cap is not None
        if (self.action == "edit") != has_edits:
            raise ValueError("Supply discount or redemption changes only when editing.")
        return self


class DecisionResult(BaseModel):
    recommendation_id: str
    version: int
    status: Literal["pending", "approved", "rejected"]
    campaign_id: str | None = None


class ResponseObservations(BaseModel):
    transaction_ids: list[int] = Field(max_length=10000)
    confirmed_complete: Literal[True]


@router.get("/{merchant_id}/campaigns/{campaign_id}/response-transactions")
def campaign_response_transactions(merchant_id: str, campaign_id: str, db: Database):
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        campaign = connection.execute(select(models.campaigns).where(
            models.campaigns.c.merchant_id == merchant_id, models.campaigns.c.id == campaign_id)).mappings().one_or_none()
        if campaign is None:
            raise HTTPException(404, "Campaign not found.")
        table, deliveries = models.transactions, models.delivery_events
        rows = connection.execute(select(table.c.id, table.c.customer_id, table.c.occurred_at)
            .join(deliveries, (deliveries.c.merchant_id == table.c.merchant_id) & (deliveries.c.customer_id == table.c.customer_id))
            .where(table.c.merchant_id == merchant_id, deliveries.c.campaign_id == campaign_id,
                   table.c.occurred_at >= campaign["starts_at"], table.c.occurred_at < campaign["ends_at"])
            .order_by(table.c.occurred_at, table.c.id)).mappings().all()
    return [dict(row) for row in rows]


@router.put("/{merchant_id}/campaigns/{campaign_id}/responses")
def record_campaign_responses(merchant_id: str, campaign_id: str, request: ResponseObservations, db: Database):
    """Record confirmed redemptions, including an explicitly confirmed zero."""
    ids = request.transaction_ids
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "Transaction IDs must be unique.")
    with db.begin() as connection:
        find_merchant(connection, merchant_id, write=True)
        campaign = connection.execute(select(models.campaigns).where(
            models.campaigns.c.merchant_id == merchant_id, models.campaigns.c.id == campaign_id,
        ).with_for_update()).mappings().one_or_none()
        if campaign is None:
            raise HTTPException(404, "Campaign not found.")
        if campaign["status"] != "completed" or campaign["scenario"] != "observed":
            raise HTTPException(409, "Complete an observed campaign before recording its responses.")
        candidate = Candidate.model_validate(campaign["snapshot"]["candidate"])
        if candidate.switchback_slots:
            raise HTTPException(409, "Response recording currently requires customer assignments.")
        delivered = set(connection.scalars(select(models.delivery_events.c.customer_id).where(
            models.delivery_events.c.merchant_id == merchant_id, models.delivery_events.c.campaign_id == campaign_id)))
        if not delivered:
            raise HTTPException(409, "There are no recorded deliveries to learn from.")
        transactions = list(connection.execute(select(models.transactions).where(
            models.transactions.c.merchant_id == merchant_id, models.transactions.c.id.in_(ids),
        )).mappings())
        if len(transactions) != len(ids) or any(row["customer_id"] not in delivered or not
                campaign["starts_at"] <= row["occurred_at"] < campaign["ends_at"] for row in transactions):
            raise HTTPException(422, "Each transaction must belong to a delivered customer during the campaign window.")
        if len({row["customer_id"] for row in transactions}) != len(transactions) or len(ids) > candidate.redemption_cap:
            raise HTTPException(422, "Use at most one transaction per customer within the offer limit.")
        if ids:
            matched = set(connection.scalars(select(models.transaction_items.c.transaction_id).where(
                models.transaction_items.c.merchant_id == merchant_id,
                models.transaction_items.c.transaction_id.in_(ids),
                models.transaction_items.c.item_id.in_([item.id for item in candidate.items]),
            )))
            if matched != set(ids):
                raise HTTPException(422, "Each transaction must include an offered item.")
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        table = models.campaign_observations
        stmt = pg_insert(table).values(merchant_id=merchant_id, campaign_id=campaign_id,
            transaction_ids=sorted(ids), delivered_count=len(delivered), recorded_at=datetime.now(UTC))
        connection.execute(stmt.on_conflict_do_update(index_elements=list(table.primary_key.columns),
            set_={"transaction_ids": stmt.excluded.transaction_ids, "delivered_count": stmt.excluded.delivered_count,
                  "recorded_at": stmt.excluded.recorded_at}))
        from .campaign_workflow import refresh_observed_results
        refresh_observed_results(connection, merchant_id, campaign_id)
        audit(connection, merchant_id, campaign_id, "responses_recorded", datetime.now(UTC),
              responses=len(ids), delivered=len(delivered))
    return {"recorded_responses": len(ids), "delivered": len(delivered), "transaction_ids": sorted(ids)}


def require_row(row, message):
    if row is None:
        raise HTTPException(status_code=404, detail=message)
    return row


def inbox_for(connection: Connection, merchant_id: str, opportunity, as_of: datetime) -> Inbox:
    if opportunity is None:
        return Inbox()
    table, events = models.recommendations, models.audit_events
    latest = (select(table).where(table.c.merchant_id == merchant_id, table.c.opportunity_id == opportunity["id"])
              .distinct(table.c.id).order_by(table.c.id, table.c.version.desc()).subquery())
    rows = connection.execute(select(latest).order_by(latest.c.rank)).mappings().all()
    records = []
    for row in rows:
        item = Recommendation.model_validate(row)
        item.audit = [AuditEvent.model_validate(event) for event in connection.execute(select(events).where(
            events.c.merchant_id == merchant_id, events.c.entity_id == row["id"],
        ).order_by(events.c.occurred_at, events.c.id)).mappings()]
        if item.status == "pending" and item.candidate.starts_at <= as_of:
            item.status = "expired"
        records.append(item)
    return Inbox(opportunity_id=opportunity["id"], blocked=opportunity["blocked"], recommendations=records)


@router.get("/{merchant_id}/recommendations")
def list_recommendations(merchant_id: str, db: Database) -> Inbox:
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        clock = get_clock(connection, merchant_id)
        opportunities = models.opportunities
        row = connection.execute(select(opportunities).where(opportunities.c.merchant_id == merchant_id)
                                 .order_by(opportunities.c.created_at.desc()).limit(1)).mappings().one_or_none()
        return inbox_for(connection, merchant_id, row, clock.as_of)


@router.post("/{merchant_id}/recommendations/generate")
def generate(merchant_id: str, db: Database, request: GenerateOffers | None = None) -> Inbox:
    try:
        demand = get_demand_forecast(merchant_id, db)
    except HTTPException as error:
        if error.status_code != 503:
            raise
        demand = None
    return generate_with_forecast(merchant_id, db, demand, request)


def generate_with_forecast(merchant_id: str, db: Database, demand, request: GenerateOffers | None = None) -> Inbox:
    """Create drafts using a previously obtained demand forecast (or a labelled fallback)."""
    from .offer_planning import plan_discounts
    with db.connect() as connection:
        planning_profile = load_profile(connection, find_merchant(connection, merchant_id))
    discounts = plan_discounts(db, planning_profile, demand)
    with db.begin() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id, write=True))
        clock = get_clock(connection, merchant_id)
        if demand and ((demand.as_of and datetime.fromisoformat(demand.as_of) != clock.as_of)
                       or (demand.profile_version is not None and demand.profile_version != profile.version)):
            demand = None
        if profile.version != planning_profile.version:
            discounts = (800, 1200)
        ranked, blocked = generate_candidates(connection, profile, clock.as_of, clock.available_through, demand, discounts)
        feasible = []
        for candidate, forecast in ranked:
            issues = reservation_issues(connection, profile, candidate)
            if issues:
                blocked.extend(issues)
            else:
                feasible.append((candidate, forecast))
        ranked, blocked = feasible, sorted(set(blocked))
        if request and request.explore:
            ranked = explore_offers(connection, merchant_id, clock.as_of, ranked)
        if not ranked and not blocked:
            blocked = ["No offer fits the current preferences, budget reservations and campaign windows."]
        opportunities, recommendations = models.opportunities, models.recommendations
        fingerprint = str(stable_seed(
            merchant_id, profile.version, clock.as_of.isoformat(), blocked,
            [(candidate.model_dump_json(), forecast.model_dump_json()) for candidate, forecast in ranked],
        ))
        query = select(opportunities).where(opportunities.c.merchant_id == merchant_id, opportunities.c.id == fingerprint)
        opportunity = connection.execute(query).mappings().one_or_none()
        if opportunity is None:
            connection.execute(insert(opportunities).values(
                merchant_id=merchant_id, id=fingerprint, created_at=datetime.now(UTC),
                objective=profile.objective, blocked=blocked,
            ))
            if ranked:
                connection.execute(insert(recommendations), [
                    dict(merchant_id=merchant_id, id=f"{fingerprint}-{rank}", version=1, opportunity_id=fingerprint,
                         rank=rank, status="pending", candidate=candidate.model_dump(mode="json"),
                         forecast=forecast.model_dump(mode="json"))
                    for rank, (candidate, forecast) in enumerate(ranked, 1)
                ])
            opportunity = connection.execute(query).mappings().one()
        else:
            # A former ranking can become current again after a reservation is released.
            connection.execute(update(opportunities).where(
                opportunities.c.merchant_id == merchant_id, opportunities.c.id == fingerprint,
            ).values(created_at=datetime.now(UTC)))
        return inbox_for(connection, merchant_id, opportunity, clock.as_of)


@router.post(
    "/{merchant_id}/recommendations/{recommendation_id}/decision",
    responses={409: {"description": "Recommendation stale, expired, disallowed, or idempotency key reused"}},
)
def decide(merchant_id: str, recommendation_id: str, request: OfferDecision, db: Database) -> DecisionResult:
    with db.begin() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id, write=True))
        as_of = get_clock(connection, merchant_id).as_of
        table, decisions = models.recommendations, models.decisions
        serialized = request.model_dump(mode="json")
        existing = connection.execute(select(decisions).where(
            decisions.c.merchant_id == merchant_id, decisions.c.idempotency_key == request.idempotency_key,
        )).mappings().one_or_none()
        if existing is not None:
            if existing["recommendation_id"] != recommendation_id or existing["request"] != serialized:
                raise HTTPException(409, "That idempotency key is already used for another decision.")
            return DecisionResult.model_validate(existing["response"])

        row = require_row(connection.execute(select(table).where(
            table.c.merchant_id == merchant_id, table.c.id == recommendation_id,
        ).order_by(table.c.version.desc()).limit(1)).mappings().one_or_none(), "Recommendation not found")
        item = Recommendation.model_validate(row)
        if item.version != request.version or item.status != "pending" or item.candidate.starts_at <= as_of:
            raise HTTPException(409, "This recommendation version is no longer pending. Refresh and review the latest card.")
        candidate = item.candidate
        if request.action == "edit":
            changes = request.model_dump(include={"discount_bps", "redemption_cap"}, exclude_none=True)
            candidate = candidate.model_copy(update=changes)

        result = DecisionResult(
            recommendation_id=recommendation_id, version=item.version + (request.action == "edit"),
            status={"approve": "approved", "edit": "pending", "reject": "rejected"}[request.action],
        )
        if request.action != "reject":
            issues = guardrail_issues(connection, profile, candidate, as_of)
            issues.extend(reservation_issues(connection, profile, candidate))
            history = read_orders(connection, merchant_id, as_of - LOOKBACK, as_of)
            if bool(candidate.switchback_slots) == customer_assignment_reliable(history):
                issues.append("Customer assignment reliability changed. Generate a new recommendation.")
            if candidate.switchback_slots:
                audience = []
                size = switchback_forecast_size(candidate)
            else:
                audience = eligible_customers(connection, merchant_id, candidate.segment, as_of, candidate.starts_at, history)
                arm_limit = LOW_SAMPLE_PER_ARM if request.action == "approve" and request.scenario == "inconclusive" else TARGET_PER_ARM
                size = min(len(audience) // 2, arm_limit)
            forecast = score(candidate, size)
            if size < 2:
                issues.append("Too few eligible customers to form two experiment groups.")
            if forecast.incremental_profit_paise <= 0 or forecast.positive_profit_probability < .70:
                issues.append("The positive contribution-profit gate failed.")
            if candidate.strategy == "objective_revenue" and forecast.incremental_revenue_paise <= 0:
                issues.append("Expected incremental revenue must increase.")
            if issues:
                raise HTTPException(409, " ".join(issues))
            if request.action == "approve":
                result.campaign_id = str(uuid5(NAMESPACE_URL, f"merchantmind:{merchant_id}:{recommendation_id}:{item.version}"))
            else:
                connection.execute(insert(table).values(
                    merchant_id=merchant_id, id=recommendation_id, version=result.version,
                    opportunity_id=row["opportunity_id"], rank=row["rank"], status="pending",
                    candidate=candidate.model_dump(mode="json"), forecast=forecast.model_dump(mode="json"),
                ))
        connection.execute(update(table).where(
            table.c.merchant_id == merchant_id, table.c.id == recommendation_id, table.c.version == request.version,
        ).values(status="superseded" if request.action == "edit" else result.status))
        connection.execute(insert(decisions).values(
            merchant_id=merchant_id, idempotency_key=request.idempotency_key, recommendation_id=recommendation_id,
            version=request.version, action=request.action, request=serialized, response=result.model_dump(mode="json"),
            decided_at=as_of,
        ))
        audit(connection, merchant_id, recommendation_id, request.action, as_of,
              version=request.version, decision_key=request.idempotency_key)
        if result.campaign_id is not None:
            snapshot = CampaignSnapshot(
                recommendation_id=recommendation_id, version=request.version, candidate=candidate,
                forecast=forecast, guardrails=profile.guardrails,
            )
            schedule(connection, profile, request.idempotency_key, snapshot, audience, as_of, request.scenario, result.campaign_id)
        return result


def get_campaign_row(connection, merchant_id, campaign_id):
    table = models.campaigns
    return require_row(connection.execute(select(table).where(
        table.c.merchant_id == merchant_id, table.c.id == campaign_id,
    )).mappings().one_or_none(), "Campaign not found")


@router.get("/{merchant_id}/campaigns")
def list_campaigns(merchant_id: str, db: Database) -> list[CampaignDetail]:
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        table = models.campaigns
        rows = connection.execute(select(table).where(table.c.merchant_id == merchant_id)
                                  .order_by(table.c.starts_at.desc(), table.c.id)).mappings().all()
        return [campaign_detail(connection, merchant_id, row) for row in rows]


@router.get("/{merchant_id}/campaigns/{campaign_id}")
def read_campaign(merchant_id: str, campaign_id: str, db: Database) -> CampaignDetail:
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        return campaign_detail(connection, merchant_id, get_campaign_row(connection, merchant_id, campaign_id))


@router.post("/{merchant_id}/campaigns/{campaign_id}/deliver")
def deliver_campaign(merchant_id: str, campaign_id: str, db: Database) -> CampaignDetail:
    with db.begin() as connection:
        profile = load_profile(connection, find_merchant(connection, merchant_id, write=True))
        get_campaign_row(connection, merchant_id, campaign_id)
        process_campaigns(connection, profile, get_clock(connection, merchant_id).as_of)
        return campaign_detail(connection, merchant_id, get_campaign_row(connection, merchant_id, campaign_id))


@router.post("/{merchant_id}/campaigns/{campaign_id}/stop")
def stop_campaign(merchant_id: str, campaign_id: str, db: Database) -> CampaignDetail:
    with db.begin() as connection:
        find_merchant(connection, merchant_id, write=True)
        row = get_campaign_row(connection, merchant_id, campaign_id)
        if row["status"] in ACTIVE:
            as_of = get_clock(connection, merchant_id).as_of
            finish_campaign(connection, row, as_of, "The merchant stopped the experiment before completion.", stopped=True)
            row = get_campaign_row(connection, merchant_id, campaign_id)
        return campaign_detail(connection, merchant_id, row)


class LearningState(BaseModel):
    category_id: str
    strategy: str
    preference: int
    observations: int
    retired: bool


@router.get("/{merchant_id}/learning")
def read_learning(merchant_id: str, db: Database) -> list[LearningState]:
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
        table = models.learning
        return [LearningState.model_validate(row) for row in connection.execute(select(table)
                .where(table.c.merchant_id == merchant_id).order_by(table.c.category_id, table.c.strategy)).mappings()]
