export const dynamic = "force-dynamic";
export const runtime = "nodejs";

export async function POST(request: Request, context: { params: Promise<{ merchantId: string }> }) {
  const { merchantId } = await context.params;
  if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(merchantId)) return new Response("Invalid merchant", { status: 400 });
  try {
    const response = await fetch(new URL(`/api/v1/merchants/${encodeURIComponent(merchantId)}/partner/stream`,
      process.env.API_BASE_URL ?? "http://localhost:8000"), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: await request.text(),
      cache: "no-store", signal: AbortSignal.timeout(310000),
    });
    return new Response(response.body, { status: response.status, headers: {
      "Content-Type": "application/x-ndjson", "Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no",
    } });
  } catch {
    return new Response("The agent service is unavailable.", { status: 503 });
  }
}
