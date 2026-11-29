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
    "revenue": ("general", "Promote a proven seller", "Check sales history, available capacity and contribution profit."),
    "margins": ("general", "Promote higher-margin items", "Check current costs and compare the discounted margin with the historical margin."),
    "reactivation": ("win_back", "Invite lapsed customers back", "Use identified purchase history and opt-in consent."),
    "cross_selling": ("bundle", "Cross-sell items bought together", "Require observed co-purchases and known costs for both items."),
    "retention": ("repeat_visit", "Reward recent repeat customers", "Use identified repeat purchases and opt-in consent."),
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

CAFE: dict[str, PlaybookEntry] = {
    "basket_value": (
        "add_on", "Pair a coffee with a snack",
        "Use order history to find a complementary food and drink pair, then check both item costs.",
    ),
    "slow_hours": (
        "off_peak", "Invite customers during a quiet café hour",
        "Use hourly orders to find a quiet window and cap the offer to the café's spare capacity.",
    ),
}

RESTAURANT: dict[str, PlaybookEntry] = {
    "basket_value": (
        "add_on", "Pair a main with a drink or side",
        "Use items diners already buy together and check the combined cost before discounting.",
    ),
    "slow_hours": (
        "off_peak", "Promote a quiet dining window",
        "Select a quieter service hour with room for additional orders and limit redemptions to spare capacity.",
    ),
}

DAIRY: dict[str, PlaybookEntry] = {
    "repeat_visits": (
        "repeat_visit", "Invite regular dairy buyers to restock",
        "Choose a frequently purchased product with a known cost and target opted-in repeat buyers.",
    ),
    "reduce_waste": (
        "clearance", "Clear verified dairy surplus before sell-by",
        "Use a current confirmed count and end the offer by the recorded sell-by time.",
    ),
}

KIRANA: dict[str, PlaybookEntry] = {
    "basket_value": (
        "bundle", "Pair groceries customers already buy together",
        "Start with an observed basket pairing and check the cost of both items before setting the price.",
    ),
    "repeat_visits": (
        "repeat_visit", "Give recent repeat shoppers a reason to return",
        "Offer a limited next-purchase discount on a frequently purchased item with a known cost.",
    ),
}

APPAREL: dict[str, PlaybookEntry] = {
    "basket_value": (
        "bundle", "Pair apparel items that shoppers buy together",
        "Use observed co-purchases and include both item costs when pricing the bundle.",
    ),
    "reduce_waste": (
        "clearance", "Mark down confirmed end-of-season stock",
        "Use a current confirmed count, cap the offer to those units, and finish before the merchant's markdown deadline.",
    ),
}

PLAYBOOKS = {
    "bakery": BAKERY, "salon": PERSONAL_CARE, "barbershop": PERSONAL_CARE,
    "cafe": CAFE, "restaurant": RESTAURANT, "dairy": DAIRY, "kirana": KIRANA, "apparel": APPAREL,
}


def curated_strategies(context: ResearchContext) -> list[Strategy]:
    playbook = PLAYBOOKS.get(context.category_id, GENERAL)
    kind, title, summary = playbook.get(context.objective, GENERAL[context.objective])
    source_title = "MerchantMind Stage 1 curated playbook"
    if context.category_id in ("cafe", "restaurant", "dairy", "kirana", "apparel"):
        source_title = (
            "MerchantMind Stage 2 curated playbook" if context.objective in playbook else "MerchantMind general guidance"
        )
    return [Strategy(
        kind=kind, title=title, summary=summary, source_title=source_title,
    )]
