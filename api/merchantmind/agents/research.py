"""Research agent: inspect cached or curated category strategies."""
from langchain_core.tools import tool
from .base import ToolAgent
from ..research import read_research


def build_research_agent(db):
    @tool
    def read_category_research(merchant_id: str) -> dict:
        """Read available category research with provenance and source links."""
        return read_research(merchant_id, db).model_dump(mode="json")

    return ToolAgent(read_category_research, lambda state: {"merchant_id": state["merchant_id"]}, db, "Research agent")
