import Link from "next/link";

export const dynamic = "force-dynamic";

async function getReadiness(): Promise<"ready" | "database-unavailable" | "api-unavailable"> {
  const apiBase = process.env.API_BASE_URL ?? "http://localhost:8000";

  try {
    const response = await fetch(new URL("/api/v1/health/ready", apiBase), {
      cache: "no-store",
      signal: AbortSignal.timeout(3500),
    });
    const readiness = await response.json();

    if (response.ok && readiness?.status === "ready" && readiness.database === "ok") {
      return "ready";
    }

    if (response.status === 503 && readiness?.database === "unavailable") {
      return "database-unavailable";
    }
  } catch {
    return "api-unavailable";
  }

  return "api-unavailable";
}

const statusCopy = {
  ready: { label: "Ready", detail: "The API is connected to PostgreSQL." },
  "database-unavailable": {
    label: "Database unavailable",
    detail: "The API is responding, but its PostgreSQL check failed.",
  },
  "api-unavailable": {
    label: "API unavailable",
    detail: "The dashboard could not get a readiness response from the API.",
  },
};

export default async function Dashboard() {
  const readiness = await getReadiness();
  const { label, detail } = statusCopy[readiness];
  const badgeColor = readiness === "ready" ? "bg-emerald-50 text-emerald-900" : "bg-amber-50 text-amber-900";

  return (
    <>
      <header className="border-b border-emerald-950/10 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-5 sm:px-8">
          <span className="text-lg font-bold tracking-tight">MerchantMind</span>
          <nav aria-label="Dashboard" className="flex flex-wrap justify-end gap-x-4 gap-y-1 text-sm font-medium text-emerald-800">
            <Link href="/today">Today</Link>
            <Link href="/business-profile">Business profile</Link>
            <Link href="/growth-insights">Growth insights</Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-4xl px-5 py-10 sm:px-8 sm:py-16">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">System status</h1>
        <section
          aria-labelledby="api-readiness"
          className="mt-6 rounded-2xl border border-emerald-950/10 bg-white p-5 sm:p-7"
        >
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <h2 id="api-readiness" className="text-lg font-semibold">API readiness</h2>
            <span className={`rounded-full px-3 py-1 text-sm font-semibold ${badgeColor}`}>
              {label}
            </span>
          </div>
          <p className="mt-3 text-slate-700">{detail}</p>
          <form action="/" method="get" className="mt-5">
            <button
              type="submit"
              className="rounded-lg border border-emerald-900/25 px-3.5 py-2 text-sm font-semibold hover:bg-emerald-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-emerald-800"
            >
              Refresh status
            </button>
          </form>
        </section>
      </main>
    </>
  );
}
