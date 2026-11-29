"""Supervisor graph coordinating scoped MerchantMind specialist graphs."""
import logging
import math
import json
from datetime import datetime
from typing import Any, TypedDict
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from .forecast import build_forecast_agent
from .base import AgentModelError
from .guardrails import build_guardrails_agent
from .insights import build_insights_agent
from .offers import build_offer_agent
from .research import build_research_agent
from .learning import build_learning_agent
from .base import build_model
from langchain_core.messages import HumanMessage, SystemMessage
from ..partner_agent import money, route
from ..profiles import read_profile

logger = logging.getLogger(__name__)


class SupervisorState(TypedDict, total=False):
    merchant_id: str
    question: str
    history: list[str]
    intent: str
    routing_source: str
    profile: dict[str, Any]
    insights: dict[str, Any] | None
    demand: dict[str, Any] | None
    limits: dict[str, Any] | None
    offers: dict[str, Any] | None
    research: dict[str, Any] | None
    learning: dict[str, Any] | None
    warnings: list[str]
    answer: str
    link: str | None
    model_failed: bool


class MerchantOrchestrator:
    """Supervisor routes the request and coordinates the specialists' tool results."""
    def __init__(self, db):
        self.db = db
        self.insights_agent = build_insights_agent(db)
        self.forecast_agent = build_forecast_agent(db)
        self.guardrails_agent = build_guardrails_agent(db)
        self.offer_agent = build_offer_agent(db)
        self.research_agent = build_research_agent(db)
        self.learning_agent = build_learning_agent(db)
        graph = StateGraph(SupervisorState)
        for name in ("supervisor", "insights", "forecast", "research", "guardrails", "learning", "offers", "respond"):
            graph.add_node(name, getattr(self, f"_{name}"))
        graph.add_edge(START, "supervisor")
        graph.add_conditional_edges("supervisor", self._route, {
            "insights": "insights", "forecast": "forecast", "research": "research", "guardrails": "guardrails", "respond": "respond",
        })
        graph.add_conditional_edges("insights", lambda s: "forecast" if s["intent"] == "recommendations" and not s.get("model_failed") else "respond",
                                    {"forecast": "forecast", "respond": "respond"})
        graph.add_conditional_edges("forecast", lambda s: "research" if s["intent"] == "recommendations" and not s.get("model_failed") else "respond",
                                    {"research": "research", "respond": "respond"})
        graph.add_conditional_edges("research", lambda s: "guardrails" if s["intent"] == "recommendations" and not s.get("model_failed") else "respond",
                                    {"guardrails": "guardrails", "respond": "respond"})
        graph.add_conditional_edges("guardrails", lambda s: "learning" if s["intent"] == "recommendations" and not s.get("model_failed") else "respond",
                                    {"learning": "learning", "respond": "respond"})
        graph.add_conditional_edges("learning", lambda s: "offers" if not s.get("model_failed") else "respond", {"offers": "offers", "respond": "respond"})
        graph.add_edge("offers", "respond")
        graph.add_edge("respond", END)
        self.graph = graph.compile()

    @staticmethod
    def _emit(agent, status, detail):
        get_stream_writer()({"type": "agent", "agent": agent, "status": status, "detail": detail})

    def _supervisor(self, state):
        self._emit("Supervisor", "running", "Interpreting the request and choosing specialists.")
        intent, source = route(state["question"], state.get("history", []))
        # Offer questions need the full workflow, including a demand forecast.
        text = state["question"].lower()
        if intent == "help" and any(word in text for word in ("research", "playbook", "sources")):
            intent = "research"
        profile = read_profile(state["merchant_id"], self.db).model_dump(mode="json")
        self._emit("Supervisor", "completed", f"Selected {intent.replace('_', ' ')} workflow.")
        return {"intent": intent, "routing_source": source, "profile": profile, "warnings": []}

    @staticmethod
    def _route(state):
        return {"recommendations": "insights", "insights": "insights", "forecast": "forecast", "research": "research",
                "guardrails": "guardrails"}.get(state["intent"], "respond")

    def _run(self, state, name, key, agent, description, demand=None):
        self._emit(name, "running", description)
        writer = get_stream_writer()
        try:
            output = agent.invoke(state["merchant_id"], demand, state["question"],
                                  lambda status, detail: writer({"type": "agent", "agent": name,
                                                                 "status": status, "detail": detail}))
        except Exception as exc:
            if isinstance(exc, AgentModelError):
                logger.warning("%s model request failed", name)
            else:
                logger.exception("%s failed", name)
            detail = (str(exc) if isinstance(exc, AgentModelError) else
                      exc.detail if isinstance(exc, HTTPException) and isinstance(exc.detail, str)
                      else f"{name} could not complete its task.")
            self._emit(name, "failed", detail)
            return {key: None, "warnings": state.get("warnings", []) + [detail],
                    "model_failed": isinstance(exc, AgentModelError)}
        if name == "Insights agent":
            detail = f"Reviewed {output['order_count']} synthetic orders."
            if output["slow_slots"]:
                slot = output["slow_slots"][0]
                detail += f" Slowest observed hour: {slot['hour']:02}:00–{slot['hour'] + 1:02}:00."
        elif name == "Forecast agent":
            open_hours = [point for point in output["hours"] if point.get("is_open")]
            if open_hours:
                quiet = min(open_hours, key=lambda point: point["orders"])
                when = datetime.fromisoformat(quiet.get("open_from") or quiet["starts_at"]).astimezone(ZoneInfo(state["profile"]["timezone"])).strftime("%a %H:%M")
                detail = f"TimesFM's quietest open period starts {when}, at about {math.floor(quiet['orders'] + .5)} orders."
            else:
                detail = "TimesFM returned no open periods in the forecast window."
        elif name == "Research agent":
            if output.get("status") == "category_required":
                detail = "Category confirmation is required before research can be selected."
            else:
                detail = f"Reviewed {len(output.get('strategies', []))} {output.get('provenance') or 'available'} strategies."
        elif name == "Guardrails agent":
            detail = (f"Maximum discount {output['max_discount_bps'] / 100:g}%; "
                      f"campaign budget {money(output['budget_paise'])}; "
                      f"redemption cap {output['redemption_cap']}.")
        elif name == "Learning agent":
            detail = f"Reviewed response evidence from {len(output['campaigns'])} campaigns."
        else:
            count = sum(item["status"] == "pending" for item in output["recommendations"])
            detail = (f"Prepared {count} pending offer draft{'s' if count != 1 else ''} for review."
                      if count else "No eligible pending draft was generated; review the eligibility reasons.")
        self._emit(name, "completed", detail)
        return {key: output}

    def _insights(self, state):
        return self._run(state, "Insights agent", "insights", self.insights_agent, "Inspecting merchant sales and product pairings.")

    def _forecast(self, state):
        return self._run(state, "Forecast agent", "demand", self.forecast_agent, "Forecasting open-hour demand with TimesFM.")

    def _guardrails(self, state):
        return self._run(state, "Guardrails agent", "limits", self.guardrails_agent, "Checking discount, budget and margin limits.")

    def _research(self, state):
        return self._run(state, "Research agent", "research", self.research_agent, "Reviewing available category strategies and sources.")

    def _learning(self, state):
        return self._run(state, "Learning agent", "learning", self.learning_agent, "Reviewing recorded campaign responses.")

    def _offers(self, state):
        if not state["profile"].get("category_id"):
            self._emit("Offer agent", "needs_input", "Confirm the merchant's category before generating offers.")
            return {"offers": None}
        return self._run(state, "Offer agent", "offers", self.offer_agent,
                         "Scoring eligible offers; merchant approval is required.", state.get("demand"))

    def _respond(self, state):
        self._emit("Supervisor", "running", "Combining specialist results into a merchant answer.")
        intent, profile = state["intent"], state["profile"]
        link = None
        if state.get("model_failed"):
            answer = state.get("warnings", ["The agent's LLM is unavailable."])[-1]
        elif intent == "forecast":
            points = [point for point in (state.get("demand") or {}).get("hours", []) if point.get("is_open")]
            if points:
                point = min(points, key=lambda row: row["orders"])
                when = datetime.fromisoformat(point.get("open_from") or point["starts_at"]).astimezone(ZoneInfo(profile["timezone"])).strftime("%a %d %b, %H:%M")
                answer = (f"The quietest forecast open period starts {when}: about {math.floor(point['orders'] + .5)} orders "
                          f"(model P10–P90: {math.floor(point['p10'])}–{math.ceil(point['p90'])}). "
                          "This is an estimate from synthetic data, not a guarantee.")
            else:
                answer = "The demand forecast is unavailable or there are no open periods in the forecast window."
            link = "forecast"
        elif intent == "insights":
            data = state.get("insights")
            if data:
                answer = f"In the last eight weeks there were {data['order_count']} orders and {money(data['sales_paise'])} in synthetic sales."
                if data["slow_slots"]:
                    slot = data["slow_slots"][0]
                    answer += f" The slowest qualifying hour was {slot['hour']:02}:00–{slot['hour'] + 1:02}:00, averaging {slot['orders_per_open_hour']:.1f} orders per open hour."
            else:
                answer = "Sales insights are currently unavailable."
            link = "insights"
        elif intent == "guardrails":
            limits = state.get("limits")
            answer = (f"Your limits are {limits['max_discount_bps'] / 100:g}% maximum discount, {limits['min_margin_bps'] / 100:g}% minimum margin, {money(limits['budget_paise'])} budget and {limits['redemption_cap']} redemptions." if limits else "Offer limits are currently unavailable.")
            link = "profile"
        elif intent == "research":
            research = state.get("research") or {}
            strategies = research.get("strategies") or []
            if research.get("status") == "category_required":
                answer = "Confirm your business category before reviewing its research."
                link = "profile"
            elif strategies:
                answer = f"Available {research.get('provenance', 'curated')} research suggests: {strategies[0]['title']}. Open Growth insights to review the source and retrieval status."
                link = "insights"
            else:
                answer = "No category research is available right now."
                link = "insights"
        elif intent == "recommendations":
            if not profile.get("category_id"):
                answer = "Confirm your category in Business profile before I can prepare offers."
                link = "profile"
            elif state.get("offers") is None:
                answer = "I could not generate offer drafts. Please try again."
                link = "recommendations"
            else:
                pending = [item for item in state["offers"]["recommendations"] if item["status"] == "pending"]
                if pending:
                    item = pending[0]
                    candidate, result = item["candidate"], item["forecast"]
                    when = datetime.fromisoformat(candidate["starts_at"]).astimezone(ZoneInfo(profile["timezone"])).strftime("%a %d %b, %H:%M")
                    answer = (f"I prepared {candidate['title']} for {when}: {', '.join(x['name'] for x in candidate['items'])}, "
                              f"{candidate['discount_bps'] / 100:g}% off. Simulated incremental profit is {money(result['incremental_profit_paise'])}; "
                              f"maximum discount spend is {money(result['maximum_cost_paise'])}. Review the assumptions and approve it yourself.")
                    if not state.get("demand"):
                        answer += " TimesFM was unavailable; the offer uses historical demand instead."
                else:
                    blocked = state["offers"]["blocked"]
                    answer = "No eligible offer is currently available." + (" " + blocked[0] if blocked else "")
                link = "recommendations"
        else:
            answer = "I can help with forecasts, sales insights, offer drafts and limits. I cannot approve or send a campaign; use the recommendation controls to decide."
        if not state.get("model_failed") and intent == "insights" and state.get("insights"):
            try:
                data = state["insights"]
                evidence = {key: data.get(key) for key in ("scorecard", "recent_campaigns", "order_count", "sales_paise", "slow_slots", "customer_segments")}
                response = build_model().invoke([
                    SystemMessage(content="Answer the merchant's question concisely in plain language using only the supplied evidence. Sales growth is basis points: divide by 100 for percent. Money is in paise: divide by 100 for rupees. Compare 28-day periods when relevant. Do not infer causation from correlation or claim simulated outcomes are real. Missing evidence means unknown: never claim an unrecorded factor had no effect. Distinguish campaign responses, inferred incremental sales and overall sales growth. Give one useful next step. Do not claim campaigns were sent or approved."),
                    HumanMessage(content=json.dumps({"question": state["question"], "evidence": evidence}, default=str)),
                ])
                if isinstance(response.content, str) and response.content.strip():
                    answer = response.content
            except Exception:
                logger.warning("Could not synthesize grounded insights answer")
        self._emit("Supervisor", "completed", "Answer ready. No campaign was approved or sent.")
        return {"answer": answer, "link": link}
