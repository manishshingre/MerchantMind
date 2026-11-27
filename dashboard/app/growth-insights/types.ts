export type HourlyBaseline = {
  hour: number;
  open_hours: number;
  order_count: number;
  orders_per_open_hour: number;
};

export type Insights = {
  period_start: string;
  as_of: string;
  timezone: string;
  order_count: number;
  sales_paise: number;
  average_basket_paise: number | null;
  hourly_baselines: HourlyBaseline[];
  typical_orders_per_open_hour: number | null;
  slow_slots: HourlyBaseline[];
  item_affinities: {
    item_ids: [string, string];
    item_names: [string, string];
    item_order_counts: [number, number];
    together_orders: number;
    lift: number;
  }[];
  identified_customers: number;
  customer_segments: {
    segment: "recent_repeat" | "recent_first_time" | "lapsed";
    customer_count: number;
    opted_in_count: number;
  }[];
};

export type Research = {
  status: "category_required" | "not_searched" | "ready" | "expired" | "provider_unavailable";
  provenance: "live" | "cached" | "curated" | null;
  category_name: string | null;
  objective: "slow_hours" | "basket_value" | "repeat_visits" | "reduce_waste" | null;
  provider: string | null;
  retrieved_at: string | null;
  strategies: { title: string; summary: string; source_title: string; source_url: string | null }[];
};
