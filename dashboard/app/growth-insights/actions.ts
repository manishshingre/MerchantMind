"use server";

import { api } from "../api-client";
import type { Research } from "./types";

export async function refreshResearch(merchantId: string, force: boolean) {
  try {
    const value = await api<Research>(
      `/merchants/${encodeURIComponent(merchantId)}/research/refresh`, "POST", { force }, 50000,
    );
    return { ok: true as const, value };
  } catch (error) {
    return { ok: false as const, error: error instanceof Error ? error.message : "Research refresh failed." };
  }
}
