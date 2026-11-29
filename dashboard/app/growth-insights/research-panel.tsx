"use client";

import Link from "next/link";
import { useState } from "react";
import { refreshResearch } from "./actions";
import type { Research } from "./types";
import { objectiveLabels } from "../objectives";

const objectives = {
  ...objectiveLabels,
  slow_hours: "Busier slow hours",
  basket_value: "Higher average basket value",
  repeat_visits: "More repeat visits",
  reduce_waste: "Less waste",
};

const provenanceLabels = {
  live: "Live public research",
  cached: "Cached public research",
  curated: "Curated playbook",
};

export function ResearchPanel({ merchantId, initial }: { merchantId: string; initial: Research }) {
  const [research, setResearch] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const provider = research.provider === "groq" ? "Groq" : research.provider === "openai" ? "OpenAI" : null;

  async function refresh() {
    setBusy(true);
    setError("");
    try {
      const result = await refreshResearch(merchantId, research.retrieved_at !== null);
      if (result.ok) setResearch(result.value);
      else setError(result.error);
    } catch {
      setError("The research request failed. Try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="rounded-xl border border-emerald-950/10 bg-white p-4 sm:p-6" aria-labelledby="research-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h2 id="research-heading" className="text-lg font-semibold">Category research</h2>
          {research.objective && (
            <p className="mt-1 text-sm text-slate-700">{research.category_name} · {objectives[research.objective]}</p>
          )}
        </div>
        {research.status !== "category_required" && (
          <button
            className="rounded-md bg-emerald-900 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60"
            type="button" onClick={refresh} disabled={busy}
          >
            {busy ? "Searching…" : research.retrieved_at ? "Refresh public research" : "Search public sources"}
          </button>
        )}
      </div>
      {research.status === "category_required" && (
        <p className="mt-3 text-sm">
          Confirm your business category to see strategies.{" "}
          <Link className="font-medium text-emerald-800 underline" href={`/business-profile?merchant=${encodeURIComponent(merchantId)}`}>
            Open business profile
          </Link>
        </p>
      )}
      {busy && <p role="status" className="mt-3 text-sm">Searching public sources for this category and objective.</p>}
      {(error || research.status === "provider_unavailable") && (
        <p role="alert" className="mt-3 rounded-lg bg-amber-50 p-3 text-sm text-amber-950">
          {error || "Live research is unavailable. The strategies below are available as a fallback."}
        </p>
      )}
      {research.status === "expired" && (
        <p className="mt-3 text-sm text-amber-900">The last search is over seven days old. Refresh to check for newer sources.</p>
      )}
      {research.provenance && (
        <p className="mt-3 text-sm font-medium text-emerald-900">
          {provenanceLabels[research.provenance]}
          {provider && <> · {provider}</>}
          {research.retrieved_at && (
            <> · Retrieved <time dateTime={research.retrieved_at}>{new Date(research.retrieved_at).toISOString().slice(0, 16).replace("T", " ")} UTC</time></>
          )}
        </p>
      )}
      {research.strategies.length > 0 && (
        <ul className="mt-2 divide-y divide-emerald-950/10">
          {research.strategies.map((strategy) => (
            <li key={strategy.title} className="py-3">
              <h3 className="font-medium">{strategy.title}</h3>
              <p className="mt-1 text-sm text-slate-700">{strategy.summary}</p>
              {strategy.source_url ? (
                <a className="mt-2 inline-block break-words text-sm font-medium text-emerald-800 underline"
                  href={strategy.source_url} target="_blank" rel="noreferrer">
                  {strategy.source_title}
                </a>
              ) : (
                <p className="mt-2 text-sm text-slate-600">{strategy.source_title}</p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
