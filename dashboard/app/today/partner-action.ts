"use server";

import { api } from "../api-client";

export type PartnerAnswer = {
  answer: string;
  facts: { label: string; value: string | number }[];
  evidence_title: string | null;
  evidence_href: string | null;
};

export async function askPartner(merchantId: string, question: string) {
  try {
    const answer = await api<PartnerAnswer>(`/merchants/${encodeURIComponent(merchantId)}/ask-partner`, "POST", { question });
    return { ok: true as const, answer };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "Ask Partner is unavailable." };
  }
}
