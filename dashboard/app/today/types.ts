export type Clock = { as_of: string; available_through: string };
export type Merchant = Clock & { id: string; name: string; timezone: string };
export type Tab = "today" | "recommendations" | "campaigns" | "guardrails" | "partner" | "scorecard";
export type SwitchbackSlot = { pair: number; arm: "treatment" | "control"; starts_at: string; ends_at: string };

export type Candidate = {
  strategy: string;
  title: string;
  objective: string;
  segment: string;
  starts_at: string;
  ends_at: string;
  items: { id: string; name: string; price_paise: number; cost_paise: number }[];
  discount_bps: number;
  redemption_cap: number;
  assumptions: {
    baseline_purchase_probability: number;
    incremental_purchase_probability: number;
    basket_upgrade_probability: number;
    expected_slot_orders: number;
    learning_preference: number;
  };
  evidence: { detail: string; source: string; source_url: string | null }[];
  switchback_slots?: SwitchbackSlot[];
};

export type Forecast = {
  incremental_revenue_paise: number;
  incremental_profit_paise: number;
  p10_profit_paise: number;
  p90_profit_paise: number;
  positive_profit_probability: number;
  maximum_cost_paise: number;
  treatment_size: number;
};

export type Audit = { event: string; occurred_at: string; detail: Record<string, unknown> };
export type Recommendation = {
  id: string;
  version: number;
  rank: number;
  status: string;
  candidate: Candidate;
  forecast: Forecast;
  audit: Audit[];
};
export type Inbox = { opportunity_id: string | null; blocked: string[]; recommendations: Recommendation[] };

export type Measurement = {
  outcome: string;
  reason: string;
  difference_per_customer_paise: number | null;
  difference_per_slot_paise?: number;
  ci95_low_paise: number | null;
  ci95_high_paise: number | null;
  estimated_total_profit_paise: number | null;
  estimated_total_revenue_paise: number | null;
  discount_spend_paise: number;
  redemptions: number;
  next_action: string;
};

export type Campaign = {
  id: string;
  status: string;
  starts_at: string;
  ends_at: string;
  approval_key: string;
  budget_paise: number;
  minimum_per_arm: number;
  scenario: string;
  snapshot: { recommendation_id: string; version: number; candidate: Candidate; forecast: Forecast };
  treatment_count: number;
  holdout_count: number;
  delivered_count: number;
  activated_slots?: number;
  delivery_mode: "simulated";
  result: Measurement | null;
  observed_transaction_ids: number[] | null;
  audit: Audit[];
};
