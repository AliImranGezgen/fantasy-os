import type { NextRequest } from "next/server";
// Runtime-only upstream: no browser-visible URL or build-time environment coupling.
export const dynamic = "force-dynamic";
async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  // Keep this proxy scoped to foundation API endpoints, not an arbitrary forward proxy.
  const endpoint = path.join("/");
  if (!["health", "ready", "auth/login", "auth/me", "auth/logout"].includes(endpoint)) {
    return Response.json({ detail: "Sayfa bulunamadı." }, { status: 404 });
  }
  const origin = process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";
  const headers = new Headers();
  for (const name of ["content-type", "cookie", "origin", "x-csrf-token"]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    const response = await fetch(`${origin}/api/${endpoint}`, {
      method: request.method, headers, redirect: "manual", cache: "no-store",
      body: request.method === "POST" ? await request.text() : undefined,
      signal: AbortSignal.timeout(10_000),
    });
    const output = new Headers({ "Cache-Control": "no-store" });
    for (const name of ["content-type", "retry-after", "x-request-id"]) {
      const value = response.headers.get(name);
      if (value) output.set(name, value);
    }
    for (const cookie of response.headers.getSetCookie()) output.append("set-cookie", cookie);
    return new Response(response.body, { status: response.status, headers: output });
  } catch {
    return Response.json({ detail: "Hizmete ulaşılamıyor. Lütfen tekrar deneyin." },
      { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
export const GET = proxy;
export const POST = proxy;
