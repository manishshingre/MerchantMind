"use server";

import { api } from "../api-client";
import type { CategorySuggestion, Profile, ProfileEdit } from "./types";

type Result<T> = { ok: true; value: T } | { ok: false; error: string };

async function request<T>(
  merchantId: string, action: string, method: string, body: unknown,
): Promise<Result<T>> {
  try {
    const value = await api<T>(`/merchants/${encodeURIComponent(merchantId)}/profile${action}`, method, body);
    return { ok: true, value };
  } catch (error) {
    return { ok: false, error: error instanceof Error ? error.message : "The request failed." };
  }
}

export async function saveProfile(merchantId: string, draft: ProfileEdit) {
  return request<Profile>(merchantId, "", "PUT", draft);
}

export async function suggestCategory(merchantId: string, version: number) {
  return request<CategorySuggestion>(merchantId, "/category-suggestion", "POST", { version });
}

export async function confirmCategory(merchantId: string, version: number, taxonomyVersion: string, category: string) {
  return request<Profile>(merchantId, "/category-confirmation", "POST", {
    version, taxonomy_version: taxonomyVersion, category_id: category,
  });
}
