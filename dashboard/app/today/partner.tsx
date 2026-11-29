"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { askPartner, type PartnerAnswer } from "./partner-action";

export function Partner({ merchantId }: { merchantId: string }) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<PartnerAnswer>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setAnswer(undefined);
    try {
      const response = await askPartner(merchantId, question);
      if (response.ok) setAnswer(response.answer);
      else setError(response.error);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="mt-5 grid gap-4">
      <form className="grid gap-2 sm:max-w-xl" onSubmit={submit}>
        <label htmlFor="partner-question" className="font-medium">Ask about a campaign result or customer segment</label>
        <textarea id="partner-question" className="rounded-md border border-slate-400 bg-white p-2"
          value={question} onChange={(event) => setQuestion(event.target.value)} rows={3} maxLength={600} required />
        <div className="flex flex-wrap items-center gap-3 text-sm">
          <button className="rounded-md bg-emerald-900 px-4 py-2 font-medium text-white" disabled={busy || !question.trim()}>
            {busy ? "Looking up records…" : "Ask"}
          </button>
          <button type="button" className="underline" onClick={() => setQuestion("Who are my repeat customers?")}>Repeat customers</button>
          <button type="button" className="underline" onClick={() => setQuestion("What was my latest campaign result?")}>Latest campaign</button>
        </div>
      </form>
      {error && <p role="alert">{error}</p>}
      {answer && (
        <div className="grid gap-3 rounded-xl border border-emerald-950/10 bg-white p-4" role="status">
          <p>{answer.answer}</p>
          {answer.facts.length > 0 && <dl className="grid gap-2 sm:grid-cols-2">
            {answer.facts.map(({ label, value }) => <div key={label}><dt className="text-sm text-slate-600">{label}</dt><dd>{value}</dd></div>)}
          </dl>}
          {answer.evidence_href && <Link className="underline" href={answer.evidence_href}>{answer.evidence_title}</Link>}
        </div>
      )}
    </section>
  );
}
