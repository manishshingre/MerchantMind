"""Guardrails agent: read the merchant's configured offer limits."""
from langchain_core.tools import tool
from .base import ToolAgent
from ..profiles import read_guardrails


def build_guardrails_agent(db):
    @tool
    def read_offer_limits(merchant_id: str) -> dict:
        """Read the merchant's discount, margin, budget and redemption limits."""
        return read_guardrails(merchant_id, db).model_dump(mode="json")

    return ToolAgent(read_offer_limits, lambda state: {"merchant_id": state["merchant_id"]}, db, "Guardrails agent")
