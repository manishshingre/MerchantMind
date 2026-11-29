"""Insights agent: inspect merchant transactions and customer patterns."""
from langchain_core.tools import tool
from .base import ToolAgent
from ..insights import read_insights


def build_insights_agent(db):
    @tool
    def inspect_sales(merchant_id: str) -> dict:
        """Calculate merchant-scoped sales, slow hours, affinities and segments."""
        return read_insights(merchant_id, db).model_dump(mode="json")

    return ToolAgent(inspect_sales, lambda state: {"merchant_id": state["merchant_id"]}, db, "Insights agent")
