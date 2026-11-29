"""Forecast agent: call the TimesFM demand forecasting tool."""
from langchain_core.tools import tool
from .base import ToolAgent
from ..demand_forecast import forecast


def build_forecast_agent(db):
    @tool
    def forecast_demand(merchant_id: str) -> dict:
        """Forecast the merchant's next 24 hours from historical demand using TimesFM."""
        return forecast(merchant_id, db).model_dump(mode="json")

    return ToolAgent(forecast_demand, lambda state: {"merchant_id": state["merchant_id"]}, db, "Forecast agent")
