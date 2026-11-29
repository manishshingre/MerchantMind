"use server";

import { api } from "../api-client";

export async function getDemandForecast(merchantId: string) {
  try {
    const data = await api<{ model: string; source: string; history_hours: number; hours: { starts_at: string; orders: number; p10: number; p90: number; is_open: boolean; open_from: string | null; open_until: string | null }[] }>(
      `/merchants/${encodeURIComponent(merchantId)}/demand-forecast`, "GET", undefined, 310000);
    return { ok: true as const, data };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "Forecast unavailable." };
  }
}

export async function getForecastBacktest(merchantId: string) {
  try {
    const data = await api<{ days: number; open_hours: number; timesfm_mae_orders: number | null;
      weekly_naive_mae_orders: number | null; p10_p90_coverage: number | null; note: string }>(
      `/merchants/${encodeURIComponent(merchantId)}/forecast-backtest`, "GET", undefined, 310000);
    return { ok: true as const, data };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "Backtest unavailable." };
  }
}

type Action =
  | { kind: "generate"; explore?: boolean }
  | { kind: "decision"; id: string; version: number; decision: "approve" | "edit" | "reject"; key: string;
      scenario?: string; discount?: number; redemptionCap?: number }
  | { kind: "stop"; id: string }
  | { kind: "advance"; target: string }
  | { kind: "responses"; id: string; transactionIds: number[] }
  | { kind: "reset" };

export async function runAction(merchantId: string, action: Action) {
  const id = encodeURIComponent(merchantId);
  const merchant = `/merchants/${id}`;
  try {
    switch (action.kind) {
      case "generate":
        await api(`${merchant}/recommendations/generate`, "POST", { explore: action.explore ?? false }, 310000);
        break;
      case "decision":
        await api(`${merchant}/recommendations/${encodeURIComponent(action.id)}/decision`, "POST", {
          action: action.decision, version: action.version, idempotency_key: action.key,
          scenario: action.scenario ?? "synthetic",
          discount_bps: action.discount, redemption_cap: action.redemptionCap,
        });
        break;
      case "stop":
        await api(`${merchant}/campaigns/${encodeURIComponent(action.id)}/stop`, "POST");
        break;
      case "responses":
        await api(`${merchant}/campaigns/${encodeURIComponent(action.id)}/responses`, "PUT", { transaction_ids: action.transactionIds, confirmed_complete: true });
        break;
      case "advance":
        await api(`/demo/merchants/${id}/clock/advance`, "POST", { as_of: action.target });
        break;
      case "reset":
        await api(`/demo/merchants/${id}/reset`, "POST", { confirm: true });
        break;
    }
    return { ok: true as const };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "The request failed." };
  }
}

export async function getResponseTransactions(merchantId: string, campaignId: string) {
  try {
    const data = await api<{ id: number; customer_id: string; occurred_at: string }[]>(`/merchants/${encodeURIComponent(merchantId)}/campaigns/${encodeURIComponent(campaignId)}/response-transactions`);
    return { ok: true as const, data };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "Transactions unavailable." };
  }
}
