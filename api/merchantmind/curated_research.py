from .research_provider import ResearchContext, Strategy, StrategyKind


PlaybookEntry = tuple[StrategyKind, str, str]

BAKERY: dict[str, PlaybookEntry] = {
    "slow_hours": (
        "off_peak", "Try an afternoon pickup offer",
        "Choose a low-traffic hour using order counts. Use a limited redemption cap and record the orders.",
    ),
    "basket_value": (
        "bundle", "Pair a pastry with a drink",
        "Start with products customers already buy together. Check the costs of both items before choosing a bundle price.",
    ),
    "repeat_visits": (
        "repeat_visit", "Offer a reason to return",
        "Try a limited next-visit offer for recent buyers who opted in. Measure purchase frequency and contribution profit.",
    ),
    "reduce_waste": (
        "clearance", "Review same-day surplus before closing",
        "Check the remaining sellable stock and confirm its sell-by time. Limit any clearance offer to those units.",
    ),
}

PERSONAL_CARE: dict[str, PlaybookEntry] = {
    "slow_hours": (
        "off_peak", "Fill a quiet appointment window",
        "Select an hour with consistently spare capacity and limit the offer to available appointments.",
    ),
    "basket_value": (
        "add_on", "Offer a complementary service",
        "Pick a service customers often book alongside a core service. Include both service costs and confirm staff availability.",
    ),
    "repeat_visits": (
        "win_back", "Invite opted-in customers back",
        "Use a recent visit history to identify lapsed customers and test a capped offer with a holdout group.",
    ),
    "reduce_waste": (
        "inventory_planning", "Review product usage and unused slots",
        "Track unused appointments and products nearing expiry. Adjust bookings or ordering around the observed pattern.",
    ),
}

GENERAL: dict[str, PlaybookEntry] = {
    "slow_hours": (
        "off_peak", "Use a consistently quiet hour",
        "Compare orders across open hours and cap a small test to the available capacity.",
    ),
    "basket_value": (
        "bundle", "Test a complementary pair",
        "Look for products or services already bought together. Include both costs in the bundle calculation.",
    ),
    "repeat_visits": (
        "repeat_visit", "Test a next-visit offer",
        "Set a clear return window and compare outcomes against a holdout group of opted-in customers.",
    ),
    "reduce_waste": (
        "inventory_planning", "Record unused stock or capacity",
        "Measure recurring surplus before changing order quantities or opening hours.",
    ),
}

PLAYBOOKS = {"bakery": BAKERY, "salon": PERSONAL_CARE, "barbershop": PERSONAL_CARE}


def curated_strategies(context: ResearchContext) -> list[Strategy]:
    kind, title, summary = PLAYBOOKS.get(context.category_id, GENERAL)[context.objective]
    return [Strategy(
        kind=kind, title=title, summary=summary, source_title="MerchantMind Stage 1 curated playbook",
    )]
