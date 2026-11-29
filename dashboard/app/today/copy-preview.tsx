"use client";

import { useState } from "react";
import { loadCopy, type Locale } from "./copy-action";

export function CopyPreview({ merchantId, kind, reference, version }: {
  merchantId: string; kind: "offer" | "campaign"; reference: string; version?: number;
}) {
  const [locale, setLocale] = useState<Locale>("en");
  const [preview, setPreview] = useState<{ text: string; error: boolean }>();
  const [busy, setBusy] = useState(false);

  async function previewCopy() {
    setBusy(true);
    setPreview(undefined);
    try {
      const result = await loadCopy(merchantId, { locale, kind, reference, version });
      setPreview({ text: result.ok ? result.text : result.error, error: !result.ok });
    } finally {
      setBusy(false);
    }
  }

  return <details className="mt-3 text-sm">
    <summary className="cursor-pointer font-medium">{kind === "offer" ? "Offer copy" : "Campaign alert"}</summary>
    <div className="mt-2 flex flex-wrap items-center gap-2">
      <label>Language <select className="rounded border bg-white p-1" value={locale} disabled={busy}
        onChange={(event) => { setLocale(event.target.value as Locale); setPreview(undefined); }}>
        <option value="en">English</option><option value="hi">हिन्दी</option><option value="mr">मराठी</option>
      </select></label>
      <button type="button" className="rounded border px-2 py-1" disabled={busy} onClick={() => void previewCopy()}>
        {busy ? "Loading…" : "Preview"}
      </button>
    </div>
    {preview && <p className="mt-2" role={preview.error ? "alert" : "status"} lang={preview.error ? "en" : locale}>{preview.text}</p>}
  </details>;
}
