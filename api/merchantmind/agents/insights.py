"""Insights agent: inspect merchant transactions and customer patterns."""
from langchain_core.tools import tool
from .base import ToolAgent
from ..insights import read_insights
from ..scorecard import scorecard
from sqlalchemy import select
from .. import models


def build_insights_agent(db):
    @tool
    def inspect_sales(merchant_id: str) -> dict:
        """Calculate merchant-scoped sales, slow hours, affinities and segments."""
        report = read_insights(merchant_id, db).model_dump(mode="json")
        report["scorecard"] = scorecard(merchant_id, db).model_dump(mode="json")
        with db.connect() as connection:
            rows = connection.execute(select(models.campaigns.c.status, models.campaigns.c.scenario,
                models.campaigns.c.snapshot, models.campaign_results.c.result)
                .outerjoin(models.campaign_results, (models.campaign_results.c.merchant_id == models.campaigns.c.merchant_id)
                           & (models.campaign_results.c.campaign_id == models.campaigns.c.id))
                .where(models.campaigns.c.merchant_id == merchant_id)
                .order_by(models.campaigns.c.ends_at.desc()).limit(5)).mappings().all()
        report["recent_campaigns"] = [{"status": row.status, "scenario": row.scenario,
            "title": row.snapshot["candidate"]["title"], "result": row.result} for row in rows]
        return report

    return ToolAgent(inspect_sales, lambda state: {"merchant_id": state["merchant_id"]}, db, "Insights agent")
