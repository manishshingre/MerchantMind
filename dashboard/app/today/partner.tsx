"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

type Message = { question: string; answer: string; source: string; link: string | null };
type AgentEvent = { type: "agent"; agent: string; status: string; detail: string };
type WorkflowEvent = AgentEvent | { type: "done"; answer: string; source: string; link: string | null } | { type: "error"; detail: string };

export function Partner({ merchantId }: { merchantId: string }) {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<AgentEvent[]>([]);
  const router = useRouter();
  const query = `?merchant=${encodeURIComponent(merchantId)}`;
  const destinations: Record<string, string> = {
    profile: `/business-profile${query}`, insights: `/growth-insights${query}`,
    recommendations: `/today${query}&tab=recommendations`, forecast: `/today${query}`,
  };
  async function ask(text: string) {
    if (!text.trim() || busy) return;
    setBusy(true);
    setQuestion("");
    setProgress([]);
    try {
      const response = await fetch(`/api/partner/${encodeURIComponent(merchantId)}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, history: messages.slice(-3).map(message => message.question) }),
      });
      if (!response.ok || !response.body) throw new Error("The agent workflow is unavailable.");
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let finished = false;
      while (true) {
        const { value, done } = await reader.read();
        buffer += decoder.decode(value, { stream: !done });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";
        for (const line of lines) {
          if (!line) continue;
          const event = JSON.parse(line) as WorkflowEvent;
          if (event.type === "agent") setProgress(previous => [...previous, event]);
          else if (event.type === "error") throw new Error(event.detail);
          else if (event.type === "done") {
            finished = true;
            setMessages(previous => [...previous, { question: text, answer: event.answer, source: event.source, link: event.link }]);
          }
        }
        if (done) break;
      }
      if (!finished) throw new Error("The agent workflow ended before producing an answer.");
      router.refresh();
    } catch (error) {
      setMessages(previous => [...previous, { question: text, answer: error instanceof Error ? error.message : "The agent workflow failed.", source: "Unavailable", link: null }]);
    } finally { setBusy(false); }
  }
  function submit(event: FormEvent<HTMLFormElement>) { event.preventDefault(); void ask(question); }
  return <section className="rounded-xl border border-emerald-900/20 bg-emerald-50 p-4 sm:p-6" aria-label="Ask your growth partner">
    <h2 className="text-lg font-semibold">Ask your growth partner</h2>
    <p className="mt-1 text-sm">Ask about demand, sales, research, offers or your limits. The agents need an OpenAI API key in .env. Offer requests create drafts for your review; you always approve campaigns yourself.</p>
    <div className="mt-3 flex flex-wrap gap-2">
      {["Forecast demand", "What offer should I try?", "What are my slow hours?", "Show category research", "What are my limits?"].map(text =>
        <button key={text} type="button" disabled={busy} onClick={() => void ask(text)}
          className="rounded-md border border-emerald-900/25 bg-white px-3 py-2 text-sm disabled:opacity-50">{text}</button>)}
    </div>
    <div aria-live="polite" className="mt-3 space-y-3">
      {messages.map((message, index) => <div key={index} className="rounded-lg bg-white p-3 text-sm">
        <p className="font-semibold">You: {message.question}</p><p className="mt-1">{message.answer}</p>
        {message.link && destinations[message.link] && <Link className="mt-2 inline-block font-medium text-emerald-800 underline" href={destinations[message.link]}>Open details</Link>}
        <p className="mt-1 text-xs text-slate-600">{message.source}</p>
      </div>)}
      {busy && <p role="status" className="text-sm">Checking your data…</p>}
    </div>
    {progress.length > 0 && <details className="mt-3 rounded-lg border border-emerald-900/15 bg-white p-3 text-sm" open>
      <summary className="font-semibold">Agent activity</summary>
      <ol className="mt-2 space-y-1">{progress.map((event, index) => <li key={index}>
        <span className="font-medium">{event.agent}</span> · {event.status.replaceAll("_", " ")} · {event.detail}
      </li>)}</ol>
    </details>}
    <form onSubmit={submit} className="mt-3 flex gap-2">
      <label htmlFor="partner-question" className="sr-only">Ask a question</label>
      <input id="partner-question" value={question} onChange={event => setQuestion(event.target.value)} maxLength={1000}
        placeholder="Ask about your business" className="min-w-0 flex-1 rounded-md border border-emerald-900/25 bg-white px-3 py-2" />
      <button type="submit" disabled={busy || !question.trim()} className="rounded-md bg-emerald-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-50">Ask</button>
    </form>
  </section>;
}
