"""Inspect merchant-confirmed response evidence before proposing offers."""
from langchain_core.tools import tool
from sqlalchemy import select
from .base import ToolAgent
from .. import models


def build_learning_agent(db):
    @tool
    def inspect_campaign_learning(merchant_id: str) -> dict:
        """Inspect recorded offer responses and the campaigns they belong to."""
        with db.connect() as connection:
            rows = connection.execute(select(models.campaigns.c.snapshot,
                models.campaign_observations.c.delivered_count, models.campaign_observations.c.transaction_ids)
                .join(models.campaign_observations, (models.campaigns.c.merchant_id == models.campaign_observations.c.merchant_id)
                      & (models.campaigns.c.id == models.campaign_observations.c.campaign_id))
                .where(models.campaigns.c.merchant_id == merchant_id,
                       models.campaigns.c.ends_at <= select(models.demo_clocks.c.as_of).where(models.demo_clocks.c.merchant_id == merchant_id).scalar_subquery())
                .order_by(models.campaigns.c.ends_at.desc()).limit(20)).all()
        return {"campaigns": [{"offer": row.snapshot["candidate"]["title"],
                "delivered": row.delivered_count, "recorded_responses": len(row.transaction_ids)} for row in rows],
                "note": "Recorded redemptions are not proof of incremental visits."}
    return ToolAgent(inspect_campaign_learning, lambda state: {"merchant_id": state["merchant_id"]}, db, "Learning agent")
