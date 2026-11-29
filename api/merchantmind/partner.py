import re
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import select

from . import models
from .campaign_workflow import campaign_detail
from .demo import Database, require_demo_mode
from .insights import read_insights
from .profiles import find_merchant


router = APIRouter(prefix="/api/v1/merchants", tags=["ask partner"], dependencies=[Depends(require_demo_mode)])
Topic = Literal["segments", "campaign"]
ACTION = re.compile(r"\b(approve|activate|cancel|change|create|delete|edit|launch|modify|reject|reset|schedule|send|stop|update)\b")
CAMPAIGN = re.compile(r"\b(campaigns?|experiment|holdout|outcome|profit|results?|treatment|redemptions?)\b")
SEGMENTS = re.compile(r"\b(buyers?|customers?|lapsed|loyalty|opted|repeat|segments?|shoppers?)\b")


class Question(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=600)]
    topic: Topic | None = None
    campaign_id: Annotated[str, StringConstraints(min_length=1, max_length=64)] | None = None


class Fact(BaseModel):
    label: str
    value: str | int


class PartnerAnswer(BaseModel):
    status: Literal["answered", "unavailable", "unsupported"]
    answer: str
    facts: list[Fact] = Field(default_factory=list)
    evidence_title: str | None = None
    evidence_href: str | None = None


@router.post("/{merchant_id}/ask-partner")
def ask_partner(merchant_id: str, question: Question, db: Database) -> PartnerAnswer:
    with db.connect() as connection:
        find_merchant(connection, merchant_id)
    words = question.question.casefold()
    if ACTION.search(words):
        return PartnerAnswer(status="unsupported", answer="Ask Partner can explain your data. Use the campaign workspace for campaign decisions.")

    topic = question.topic
    if topic is None:
        if question.campaign_id or CAMPAIGN.search(words):
            topic = "campaign"
        elif SEGMENTS.search(words):
            topic = "segments"
    merchant = quote(merchant_id, safe="")
    if topic == "segments":
        report = read_insights(merchant_id, db)
        if not report.identified_customers:
            return PartnerAnswer(status="unavailable", answer="There are no identified buyers in this period to summarize.")
        labels = {"recent_repeat": "Recent repeat buyers", "recent_first_time": "Recent first-time buyers", "lapsed": "Lapsed buyers"}
        facts = [Fact(label="Identified buyers", value=report.identified_customers)]
        for item in report.customer_segments:
            label = labels[item.segment]
            facts.extend([Fact(label=label, value=item.customer_count), Fact(label=f"{label} opted in", value=item.opted_in_count)])
        return PartnerAnswer(
            status="answered", answer="The counts use identified purchase history over the eight-week insights period.",
            facts=facts, evidence_title="Customer segments in Growth Insights", evidence_href=f"/growth-insights?merchant={merchant}",
        )
    if topic == "campaign":
        with db.connect() as connection:
            table = models.campaigns
            query = select(table).where(table.c.merchant_id == merchant_id)
            if question.campaign_id:
                query = query.where(table.c.id == question.campaign_id)
            row = connection.execute(query.order_by(table.c.starts_at.desc(), table.c.id).limit(1)).mappings().first()
            detail = campaign_detail(connection, merchant_id, row) if row else None
        if detail is None or detail.result is None:
            return PartnerAnswer(status="unavailable", answer="There is no measured result for that campaign yet.")
        result = detail.result
        facts = [Fact(label="Outcome", value=result.outcome), Fact(label="Redemptions", value=result.redemptions)]
        if detail.snapshot.candidate.switchback_slots:
            facts.append(Fact(label="Completed matched slot pairs", value=result.treatment_count))
        interval_unit = "per slot" if detail.snapshot.candidate.switchback_slots else "per assigned buyer"
        for label, value in (
            ("Estimated incremental contribution profit (paise)", result.estimated_total_profit_paise),
            (f"95% interval lower bound {interval_unit} (paise)", result.ci95_low_paise),
            (f"95% interval upper bound {interval_unit} (paise)", result.ci95_high_paise),
        ):
            if value is not None:
                facts.append(Fact(label=label, value=value))
        return PartnerAnswer(
            status="answered", answer=result.reason, facts=facts,
            evidence_title=f"Campaign result for {detail.snapshot.candidate.title}",
            evidence_href=f"/today?merchant={merchant}&tab=campaigns",
        )
    return PartnerAnswer(status="unsupported", answer="Ask about customer segments or a campaign result.")
