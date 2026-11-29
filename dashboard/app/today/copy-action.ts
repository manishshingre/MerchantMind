"use server";

import { api } from "../api-client";

export type Locale = "en" | "hi" | "mr";

export async function loadCopy(merchantId: string, request: {
  locale: Locale; kind: "offer" | "campaign"; reference: string; version?: number;
}) {
  try {
    const { text } = await api<{ text: string }>(`/merchants/${encodeURIComponent(merchantId)}/localized-copy`, "POST", request);
    return { ok: true as const, text };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "Copy preview is unavailable." };
  }
}
