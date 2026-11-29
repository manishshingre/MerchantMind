export type DemoMerchant = { id: string; name: string };

export type Taxonomy = {
  version: string;
  categories: { id: string; name: string; parent_id: string | null; selectable: boolean }[];
};

export type CatalogueItem = {
  id: string;
  name: string;
  kind: "product" | "service";
  price_paise: number;
  cost_paise: number | null;
};

export type OperatingHours = {
  weekday: number;
  opens_at: string;
  closes_at: string;
  capacity_per_hour: number;
};

export type OfferLimits = {
  max_discount_bps: number;
  min_margin_bps: number;
  budget_paise: number;
  redemption_cap: number;
};

export type ProfileEdit = {
  version: number;
  description: string;
  objective: string;
  operating_hours: OperatingHours[];
  catalogue: CatalogueItem[];
  guardrails: OfferLimits;
};

export type Profile = ProfileEdit & {
  merchant_id: string;
  name: string;
  timezone: string;
  category_id: string | null;
  taxonomy_version: string | null;
};

export type CategorySuggestion = {
  profile_version: number;
  taxonomy_version: string;
  category_id: string | null;
};
