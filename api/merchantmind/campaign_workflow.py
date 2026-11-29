from datetime import UTC, datetime
from random import Random
from typing import Literal
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.engine import Connection, RowMapping

from . import models
from .experiments import Measurement, Scenario, measure, measure_switchback
from .exploration import record_outcome
from .offers import (
    LOW_SAMPLE_PER_ARM, MINIMUM_PER_ARM, TARGET_PER_ARM, Candidate, Forecast, eligible_customers,
    guardrail_issues, stable_seed,
)
from .profile_schemas import BusinessProfile, OfferLimits
from .time_slots import SWITCHBACK_PAIRS, treatment_caps


ACTIVE = ("scheduled", "running")


class AuditEvent(BaseModel):
    event: str
    occurred_at: AwareDatetime
    detail: dict


class CampaignSnapshot(BaseModel):
    recommendation_id: str
    version: int
    candidate: Candidate
    forecast: Forecast
    guardrails: OfferLimits


class CampaignDetail(BaseModel):
    id: str
    status: Literal["scheduled", "running", "completed", "stopped"]
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    approval_key: str
    budget_paise: int
    minimum_per_arm: int
    scenario: Scenario
    snapshot: CampaignSnapshot
    treatment_count: int = 0
    holdout_count: int = 0
    delivered_count: int = 0
    delivery_mode: Literal["simulated"] = "simulated"
    result: Measurement | None = None
    audit: list[AuditEvent]
    activated_slots: int | None = Field(default=None, exclude_if=lambda value: value is None)
    observed_transaction_ids: list[int] | None = None


def audit(connection: Connection, merchant_id: str, entity_id: str, event: str, at: datetime, **detail) -> None:
    event_id = f"{datetime.now(UTC):%Y%m%d%H%M%S%f}-{uuid4()}"
    connection.execute(insert(models.audit_events).values(
        merchant_id=merchant_id, id=event_id, entity_id=entity_id, event=event, occurred_at=at, detail=detail,
    ))


def campaign_detail(connection: Connection, merchant_id: str, row: RowMapping) -> CampaignDetail:
    arms, deliveries, results, events = (
        models.assignments, models.delivery_events, models.campaign_results, models.audit_events,
    )
    campaign_id = row["id"]
    counts = dict(connection.execute(select(arms.c.arm, func.count()).where(
        arms.c.merchant_id == merchant_id, arms.c.campaign_id == campaign_id,
    ).group_by(arms.c.arm)).all())
    delivered = connection.scalar(select(func.count()).select_from(deliveries).where(
        deliveries.c.merchant_id == merchant_id, deliveries.c.campaign_id == campaign_id,
    ))
    result = connection.scalar(select(results.c.result).where(
        results.c.merchant_id == merchant_id, results.c.campaign_id == campaign_id,
    ))
    observed = connection.scalar(select(models.campaign_observations.c.transaction_ids).where(
        models.campaign_observations.c.merchant_id == merchant_id,
        models.campaign_observations.c.campaign_id == campaign_id,
    ))
    events = connection.execute(select(events).where(
        events.c.merchant_id == merchant_id,
        events.c.entity_id.in_([campaign_id, row["snapshot"]["recommendation_id"]]),
    ).order_by(events.c.occurred_at, events.c.id)).mappings().all()
    slot_plan = row["snapshot"]["candidate"].get("switchback_slots") or []
    if slot_plan:
        counts = {"treatment": sum(slot["arm"] == "treatment" for slot in slot_plan),
                  "holdout": sum(slot["arm"] == "control" for slot in slot_plan)}
    return CampaignDetail(
        **row, treatment_count=counts.get("treatment", 0), holdout_count=counts.get("holdout", 0),
        delivered_count=delivered, result=result, audit=events, observed_transaction_ids=observed,
        activated_slots=sum(event["event"] == "switchback_activated" for event in events) if slot_plan else None,
    )


def reservation_issues(connection: Connection, profile: BusinessProfile, candidate: Candidate, ignore_id: str | None = None):
    table = models.campaigns
    active = list(connection.execute(select(table).where(
        table.c.merchant_id == profile.merchant_id, table.c.status.in_(ACTIVE),
        table.c.id != ignore_id if ignore_id is not None else True,
    )).mappings())
    issues = []
    if any(row["starts_at"] < candidate.ends_at and candidate.starts_at < row["ends_at"] for row in active):
        issues.append("This window overlaps an active campaign.")
    reserved = sum(row["budget_paise"] for row in active)
    if reserved + candidate.discount_paise * candidate.redemption_cap > profile.guardrails.budget_paise:
        issues.append("Active reservations leave insufficient campaign budget.")
    return issues


def schedule(
    connection: Connection, profile: BusinessProfile, approval_key: str, snapshot: CampaignSnapshot,
    audience: list[str], as_of: datetime, scenario: Scenario, campaign_id: str,
) -> None:
    candidate = snapshot.candidate
    size = min(TARGET_PER_ARM if scenario != "inconclusive" else LOW_SAMPLE_PER_ARM, len(audience) // 2)
    # The sorted audience and approved recommendation make this reproducible across fresh demo runs.
    shuffled = list(sorted(audience))
    Random(stable_seed(profile.merchant_id, snapshot.recommendation_id, snapshot.version)).shuffle(shuffled)
    connection.execute(insert(models.campaigns).values(
        merchant_id=profile.merchant_id, id=campaign_id, approval_key=approval_key,
        starts_at=candidate.starts_at, ends_at=candidate.ends_at, status="scheduled",
        budget_paise=snapshot.forecast.maximum_cost_paise,
        minimum_per_arm=SWITCHBACK_PAIRS if candidate.switchback_slots else MINIMUM_PER_ARM,
        snapshot=snapshot.model_dump(mode="json"), scenario=scenario,
    ))
    if candidate.switchback_slots:
        audit(connection, profile.merchant_id, campaign_id, "scheduled", as_of,
              matched_slot_pairs=SWITCHBACK_PAIRS, reserved_paise=snapshot.forecast.maximum_cost_paise)
        return
    connection.execute(insert(models.assignments), [
        dict(merchant_id=profile.merchant_id, campaign_id=campaign_id, customer_id=customer,
             arm="treatment" if index < size else "holdout")
        for index, customer in enumerate(shuffled[:2 * size])
    ])
    audit(connection, profile.merchant_id, campaign_id, "scheduled", as_of,
          treatment=size, holdout=size, reserved_paise=snapshot.forecast.maximum_cost_paise)


class SimulatedDelivery:
    def send(self, connection: Connection, campaign: RowMapping, treatment: set[str], at: datetime) -> None:
        if treatment:
            statement = pg_insert(models.delivery_events).on_conflict_do_nothing()
            connection.execute(statement, [
                dict(merchant_id=campaign["merchant_id"], campaign_id=campaign["id"], customer_id=customer,
                     approval_key=campaign["approval_key"], delivered_at=at)
                for customer in sorted(treatment)
            ])


def assigned(connection: Connection, campaign: RowMapping) -> dict[str, str]:
    table = models.assignments
    return dict(connection.execute(select(table.c.customer_id, table.c.arm).where(
        table.c.merchant_id == campaign["merchant_id"], table.c.campaign_id == campaign["id"],
    )).all())


def refresh_observed_results(connection: Connection, merchant_id: str, campaign_id: str | None = None) -> None:
    """Remeasure completed observed campaigns after sales or confirmed redemptions change."""
    campaigns, results = models.campaigns, models.campaign_results
    query = select(campaigns).where(campaigns.c.merchant_id == merchant_id,
        campaigns.c.scenario.in_(["observed", "synthetic"]), campaigns.c.status == "completed")
    if campaign_id is not None:
        query = query.where(campaigns.c.id == campaign_id)
    for campaign in connection.execute(query.with_for_update()).mappings().all():
        candidate = CampaignSnapshot.model_validate(campaign["snapshot"]).candidate
        if candidate.switchback_slots:
            result = measure_switchback(connection, merchant_id, campaign["id"], candidate,
                switchback_activations(connection, campaign), campaign["minimum_per_arm"], "observed", campaign["integrity_issue"])
        else:
            deliveries = models.delivery_events
            delivered = set(connection.scalars(select(deliveries.c.customer_id).where(
                deliveries.c.merchant_id == merchant_id, deliveries.c.campaign_id == campaign["id"])))
            observation = connection.execute(select(models.campaign_observations).where(
                models.campaign_observations.c.merchant_id == merchant_id,
                models.campaign_observations.c.campaign_id == campaign["id"])).mappings().one_or_none()
            ids = observation["transaction_ids"] if observation else []
            if ids:
                tx = models.transactions
                rows = connection.execute(select(tx).where(tx.c.merchant_id == merchant_id, tx.c.id.in_(ids))).mappings().all()
                matches = set(connection.scalars(select(models.transaction_items.c.transaction_id).where(
                    models.transaction_items.c.merchant_id == merchant_id,
                    models.transaction_items.c.transaction_id.in_(ids),
                    models.transaction_items.c.item_id.in_([item.id for item in candidate.items]))))
                if len(rows) != len(ids) or matches != set(ids) or any(
                    row["customer_id"] not in delivered or not campaign["starts_at"] <= row["occurred_at"] < campaign["ends_at"] for row in rows
                ) or len({row["customer_id"] for row in rows}) != len(rows):
                    raise ValueError("A confirmed redemption no longer matches its campaign transaction")
            result = measure(connection, merchant_id, campaign["id"], candidate, assigned(connection, campaign),
                delivered, campaign["minimum_per_arm"], "observed", campaign["integrity_issue"])
            result.redemptions = len(ids)
            result.discount_spend_paise = len(ids) * candidate.discount_paise
        connection.execute(update(results).where(results.c.merchant_id == merchant_id,
            results.c.campaign_id == campaign["id"]).values(result=result.model_dump(mode="json")))


def generate_synthetic_purchases(connection: Connection, campaign: RowMapping, candidate: Candidate) -> list[int]:
    """Generate reproducible demo purchases, linked to the delivered customer and offer."""
    merchant_id, campaign_id = campaign["merchant_id"], campaign["id"]
    delivered = sorted(connection.scalars(select(models.delivery_events.c.customer_id).where(
        models.delivery_events.c.merchant_id == merchant_id, models.delivery_events.c.campaign_id == campaign_id)))
    rng = Random(stable_seed(merchant_id, campaign_id, "demo purchases"))
    rate = min(1.0, candidate.assumptions.baseline_purchase_probability + candidate.assumptions.incremental_purchase_probability)
    buyers = [customer for customer in delivered if rng.random() < rate][:candidate.redemption_cap]
    ids = []
    for customer in buyers:
        txid = 1_500_000_000 + stable_seed(merchant_id, campaign_id, customer) % 600_000_000
        while connection.scalar(select(models.transactions.c.id).where(
            models.transactions.c.merchant_id == merchant_id, models.transactions.c.id == txid)) is not None:
            txid = 1_500_000_000 + ((txid - 1_500_000_000 + 1) % 600_000_000)
        occurred_at = candidate.starts_at + (candidate.ends_at - candidate.starts_at) * (0.05 + 0.9 * rng.random())
        connection.execute(insert(models.transactions).values(merchant_id=merchant_id, id=txid,
            customer_id=customer, occurred_at=occurred_at))
        remaining = candidate.offer_price
        for index, item in enumerate(candidate.items):
            price = remaining if index == len(candidate.items) - 1 else candidate.offer_price * item.price_paise // candidate.list_price
            remaining -= price
            connection.execute(insert(models.transaction_items).values(merchant_id=merchant_id, transaction_id=txid,
                line_number=index + 1, item_id=item.id, quantity=1, unit_price_paise=price, unit_cost_paise=item.cost_paise))
        ids.append(txid)
    connection.execute(insert(models.campaign_observations).values(merchant_id=merchant_id, campaign_id=campaign_id,
        transaction_ids=ids, delivered_count=len(delivered), recorded_at=campaign["ends_at"]))
    audit(connection, merchant_id, campaign_id, "synthetic_purchases", campaign["ends_at"], purchases=len(ids), delivered=len(delivered))
    return ids


def finish_campaign(
    connection: Connection, campaign: RowMapping, at: datetime, integrity: str | None, *, stopped: bool = False,
) -> None:
    merchant_id, campaign_id = campaign["merchant_id"], campaign["id"]
    snapshot = CampaignSnapshot.model_validate(campaign["snapshot"])
    candidate = snapshot.candidate
    if connection.scalar(select(models.campaign_results.c.campaign_id).where(
        models.campaign_results.c.merchant_id == merchant_id, models.campaign_results.c.campaign_id == campaign_id)):
        return
    synthetic_ids = []
    if campaign["scenario"] == "synthetic" and not candidate.switchback_slots and not integrity and not stopped:
        synthetic_ids = generate_synthetic_purchases(connection, campaign, candidate)
    if candidate.switchback_slots:
        result = measure_switchback(
            connection, merchant_id, campaign_id, candidate, switchback_activations(connection, campaign),
            campaign["minimum_per_arm"], campaign["scenario"], integrity, cutoff=at if stopped else None,
        )
    else:
        table = models.delivery_events
        delivered = set(connection.scalars(select(table.c.customer_id).where(
            table.c.merchant_id == merchant_id, table.c.campaign_id == campaign_id,
        )))
        result = measure(
            connection, merchant_id, campaign_id, candidate, assigned(connection, campaign), delivered,
            campaign["minimum_per_arm"], campaign["scenario"], integrity, cutoff=at if stopped else None,
        )
        if campaign["scenario"] == "synthetic":
            result.redemptions = len(synthetic_ids)
            result.discount_spend_paise = len(synthetic_ids) * candidate.discount_paise
    results = models.campaign_results
    inserted = connection.execute(pg_insert(results).values(
        merchant_id=merchant_id, campaign_id=campaign_id, measured_at=at, result=result.model_dump(mode="json"),
    ).on_conflict_do_nothing().returning(results.c.campaign_id)).scalar_one_or_none()
    if inserted is None:
        return
    campaigns = models.campaigns
    status = "stopped" if stopped else "completed"
    connection.execute(update(campaigns).where(campaigns.c.merchant_id == merchant_id, campaigns.c.id == campaign_id)
                       .values(status=status, integrity_issue=integrity))
    audit(connection, merchant_id, campaign_id, status, at, outcome=result.outcome, reason=result.reason)
    if result.outcome != "inconclusive" and campaign["scenario"] not in ("observed", "synthetic"):
        record_outcome(connection, merchant_id, candidate, profitable=result.outcome == "profitable")
        learning = models.learning
        retirement = result.outcome == "loss"
        write = pg_insert(learning).values(
            merchant_id=merchant_id, category_id=candidate.category_id, strategy=candidate.strategy,
            preference=0 if retirement else 145, observations=1, retired=retirement,
        )
        connection.execute(write.on_conflict_do_update(
            index_elements=list(learning.primary_key.columns),
            set_={
                "preference": 0 if retirement else func.least(200, learning.c.preference + 145),
                "observations": learning.c.observations + 1,
                "retired": retirement,
            },
        ))
        audit(connection, merchant_id, campaign_id, "learning_applied", at, strategy=candidate.strategy, retired=retirement)


def switchback_activations(connection: Connection, campaign: RowMapping) -> set[datetime]:
    events = models.audit_events
    return set(connection.scalars(select(events.c.occurred_at).where(
        events.c.merchant_id == campaign["merchant_id"], events.c.entity_id == campaign["id"],
        events.c.event == "switchback_activated",
    )))


def process_switchback(
    connection: Connection, profile: BusinessProfile, campaign: RowMapping, candidate: Candidate, as_of: datetime,
) -> None:
    activated = switchback_activations(connection, campaign)
    caps = treatment_caps(candidate.switchback_slots, candidate.redemption_cap)
    for slot in candidate.switchback_slots:
        if slot.arm == "control" or slot.starts_at > as_of or slot.starts_at in activated:
            continue
        issues = guardrail_issues(connection, profile, candidate, slot.starts_at)
        issues.extend(reservation_issues(connection, profile, candidate, campaign["id"]))
        if issues:
            finish_campaign(connection, campaign, slot.starts_at, issues[0], stopped=True)
            return
        audit(connection, profile.merchant_id, campaign["id"], "switchback_activated", slot.starts_at,
              pair=slot.pair, redemption_cap=caps[slot.starts_at])
    if campaign["ends_at"] <= as_of:
        finish_campaign(connection, campaign, campaign["ends_at"], None)
    elif campaign["status"] == "scheduled":
        campaigns = models.campaigns
        connection.execute(update(campaigns).where(
            campaigns.c.merchant_id == profile.merchant_id, campaigns.c.id == campaign["id"],
        ).values(status="running"))


def process_campaigns(connection: Connection, profile: BusinessProfile, as_of: datetime) -> None:
    campaigns = models.campaigns
    for campaign in connection.execute(select(campaigns).where(
        campaigns.c.merchant_id == profile.merchant_id, campaigns.c.status.in_(ACTIVE),
        campaigns.c.starts_at <= as_of,
    ).order_by(campaigns.c.starts_at, campaigns.c.id)).mappings().all():
        snapshot = CampaignSnapshot.model_validate(campaign["snapshot"])
        candidate, starts = snapshot.candidate, campaign["starts_at"]
        if candidate.switchback_slots:
            process_switchback(connection, profile, campaign, candidate, as_of)
            continue
        integrity = campaign["integrity_issue"]
        if campaign["status"] == "scheduled":
            issues = guardrail_issues(connection, profile, candidate, starts)
            issues.extend(reservation_issues(connection, profile, candidate, campaign["id"]))
            if issues:
                finish_campaign(connection, campaign, starts, issues[0], stopped=True)
                continue
            originally_assigned = {customer for customer, arm in assigned(connection, campaign).items() if arm == "treatment"}
            # Current consent is checked again; the timestamp cutoff prevents borrowing later synthetic history.
            eligible = set(eligible_customers(connection, profile.merchant_id, candidate.segment, starts, starts))
            recipients = originally_assigned & eligible
            if recipients != originally_assigned:
                integrity = "Some assigned treatment customers were ineligible at simulated delivery."
            SimulatedDelivery().send(connection, campaign, recipients, starts)
            connection.execute(update(campaigns).where(
                campaigns.c.merchant_id == profile.merchant_id, campaigns.c.id == campaign["id"],
            ).values(status="running", integrity_issue=integrity))
            audit(connection, profile.merchant_id, campaign["id"], "simulated_delivery", starts, delivered=len(recipients))
        if campaign["ends_at"] <= as_of:
            finish_campaign(connection, campaign, campaign["ends_at"], integrity)
