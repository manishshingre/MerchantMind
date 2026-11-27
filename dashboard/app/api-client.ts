export async function api<T>(path: string, method = "GET", body?: unknown, timeoutMs = 15000): Promise<T> {
  let response: Response;
  try {
    response = await fetch(new URL(`/api/v1${path}`, process.env.API_BASE_URL ?? "http://localhost:8000"), {
      method,
      cache: "no-store",
      signal: AbortSignal.timeout(timeoutMs),
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new Error("Could not reach the MerchantMind API. Try again.");
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}));
    if (typeof payload.detail === "string") throw new Error(payload.detail);
    if (Array.isArray(payload.detail)) {
      const issue = payload.detail[0];
      const field = issue?.loc?.at(-1);
      if (typeof field === "string" && field !== "body") {
        throw new Error(`${field.replaceAll("_", " ")}. ${issue.msg}`);
      }
      if (issue?.msg) throw new Error(issue.msg);
    }
    throw new Error("MerchantMind could not complete this request. Try again.");
  }
  return response.json() as Promise<T>;
}
