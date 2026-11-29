"""Offer agent: build guarded recommendation drafts using forecast evidence."""
from langchain_core.tools import tool
from .base import ToolAgent
from ..demand_forecast import DemandForecast
from ..growth_workflow import generate_with_forecast


def build_offer_agent(db):
    @tool
    def create_offer_drafts(merchant_id: str, demand: dict | None = None) -> dict:
        """Generate and persist pending offers; never approve or deliver them."""
        prediction = DemandForecast.model_validate(demand) if demand else None
        return generate_with_forecast(merchant_id, db, prediction).model_dump(mode="json")

    return ToolAgent(create_offer_drafts, lambda state: {"merchant_id": state["merchant_id"], "demand": state.get("demand")}, db, "Offer agent")
