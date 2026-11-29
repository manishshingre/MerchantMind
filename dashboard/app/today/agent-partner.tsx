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
  return <section className="agent-panel" aria-label="Ask your growth partner">
    <div className="flex items-center gap-3"><span aria-hidden="true" className="agent-avatar">✳</span><div><p className="agent-label">YOUR GROWTH TEAM <span>● READY</span></p><h2 className="text-xl font-semibold tracking-tight">What can we work on?</h2></div></div>
    <p className="mt-1 text-sm text-slate-600">Get help with sales, demand and offers. You decide before any campaign is scheduled.</p>
    <div className="mt-3 flex flex-wrap gap-2">
      {["What offer should I try?", "What are my slow hours?"].map(text =>
        <button key={text} type="button" disabled={busy} onClick={() => void ask(text)}
          className="rounded-full border border-violet-200 bg-white px-3 py-2 text-sm font-medium text-violet-900 hover:bg-violet-100 disabled:opacity-50">✧ &nbsp;{text}</button>)}
    </div>
    <div aria-live="polite" className="mt-3 space-y-3">
      {messages.map((message, index) => <div key={index} className="rounded-lg bg-white p-3 text-sm">
        <p className="font-semibold">You: {message.question}</p><p className="mt-1">{message.answer}</p>
        {message.link && destinations[message.link] && <Link className="mt-2 inline-block font-medium text-emerald-800 underline" href={destinations[message.link]}>Open details</Link>}
        <details className="mt-1 text-xs text-slate-600"><summary className="cursor-pointer">Source</summary>{message.source}</details>
      </div>)}
      {busy && <p role="status" className="text-sm">Checking your data…</p>}
    </div>
    {progress.length > 0 && <details className="mt-3 rounded-xl border border-violet-100 bg-white p-3 text-sm" open={busy ? true : undefined}>
      <summary className="font-semibold">Agent activity · {progress.at(-1)?.agent}</summary>
      <ol className="mt-2 space-y-1">{progress.map((event, index) => <li key={index}>
        <span className="font-medium">{event.agent}</span> · {event.status.replaceAll("_", " ")} · {event.detail}
      </li>)}</ol>
    </details>}
    <form onSubmit={submit} className="mt-3 flex gap-2">
      <label htmlFor="partner-question" className="sr-only">Ask a question</label>
      <input id="partner-question" value={question} onChange={event => setQuestion(event.target.value)} maxLength={1000}
        placeholder="Ask about your business..." className="min-w-0 flex-1 rounded-xl border border-emerald-900/15 bg-slate-50 px-4 py-3 text-sm" />
      <button type="submit" disabled={busy || !question.trim()} className="rounded-xl bg-[#654bb4] px-5 py-2 text-sm font-semibold text-white hover:bg-[#503994] disabled:opacity-50">Ask ↗</button>
    </form>
  </section>;
}
