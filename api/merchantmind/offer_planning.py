"""Ask the model for bounded discount candidates; deterministic checks remain authoritative."""
import logging
import os
from pydantic import BaseModel, Field
from sqlalchemy import select
from . import models

log = logging.getLogger(__name__)


class DiscountPlan(BaseModel):
    discounts_bps: list[int] = Field(min_length=1, max_length=4)


def plan_discounts(db, profile, demand):
    fallback = (800, 1200)
    if not profile.category_id or not os.getenv("OPENAI_API_KEY", "").strip():
        return fallback
    try:
        from .agents.base import build_model
        from langchain_core.messages import HumanMessage, SystemMessage
        import json
        with db.connect() as connection:
            observations = connection.execute(select(models.campaigns.c.snapshot,
                models.campaign_observations.c.delivered_count, models.campaign_observations.c.transaction_ids)
                .join(models.campaign_observations, (models.campaigns.c.merchant_id == models.campaign_observations.c.merchant_id)
                      & (models.campaigns.c.id == models.campaign_observations.c.campaign_id))
                .where(models.campaigns.c.merchant_id == profile.merchant_id,
                       models.campaigns.c.ends_at <= select(models.demo_clocks.c.as_of).where(models.demo_clocks.c.merchant_id == profile.merchant_id).scalar_subquery())
                .order_by(models.campaigns.c.ends_at.desc()).limit(12)).all()
        evidence = [{"strategy": row.snapshot["candidate"]["strategy"],
                     "discount_bps": row.snapshot["candidate"]["discount_bps"],
                     "delivered": row.delivered_count, "responses": len(row.transaction_ids)} for row in observations]
        context = {"category": profile.category_id, "objective": profile.objective,
                   "max_discount_bps": profile.guardrails.max_discount_bps,
                   "minimum_margin_bps": profile.guardrails.min_margin_bps,
                   "budget_paise": profile.guardrails.budget_paise,
                   "catalogue": [item.model_dump(mode="json") for item in profile.catalogue],
                   "past_responses": evidence,
                   "forecast_available": demand is not None}
        model = build_model().with_structured_output(DiscountPlan)
        plan = model.invoke([SystemMessage(content="Propose 1 to 4 distinct integer discount candidates in basis points for merchant offer tests. Use the business objective, prices, costs, limits and past response evidence. A response is not causal proof; zero responses should encourage a measured alternative, not a reckless discount. Never exceed the maximum discount. Do not assume unlimited budget or invent evidence."),
                             HumanMessage(content=json.dumps(context))])
        valid = tuple(dict.fromkeys(value for value in plan.discounts_bps
                                    if 0 < value <= profile.guardrails.max_discount_bps))
        return valid or fallback
    except Exception:
        log.warning("Offer planning model unavailable; using standard candidate discounts")
        return fallback
