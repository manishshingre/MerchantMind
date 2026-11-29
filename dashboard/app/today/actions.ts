"use server";

import { api } from "../api-client";

type Action =
  | { kind: "generate"; explore?: boolean }
  | { kind: "decision"; id: string; version: number; decision: "approve" | "edit" | "reject"; key: string;
      scenario?: string; discount?: number; redemptionCap?: number }
  | { kind: "stop"; id: string }
  | { kind: "advance"; target: string }
  | { kind: "reset" };

export async function runAction(merchantId: string, action: Action) {
  const id = encodeURIComponent(merchantId);
  const merchant = `/merchants/${id}`;
  try {
    switch (action.kind) {
      case "generate":
        await api(`${merchant}/recommendations/generate`, "POST", { explore: action.explore ?? false });
        break;
      case "decision":
        await api(`${merchant}/recommendations/${encodeURIComponent(action.id)}/decision`, "POST", {
          action: action.decision, version: action.version, idempotency_key: action.key,
          scenario: action.scenario ?? "profitable",
          discount_bps: action.discount, redemption_cap: action.redemptionCap,
        });
        break;
      case "stop":
        await api(`${merchant}/campaigns/${encodeURIComponent(action.id)}/stop`, "POST");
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
