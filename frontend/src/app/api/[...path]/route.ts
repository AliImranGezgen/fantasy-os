import type { NextRequest } from "next/server";
export const dynamic = "force-dynamic";
const UUID = "[0-9a-fA-F-]{36}";
const allowed = new RegExp(
  `^(health|ready|auth/(login|me|logout)|v1/(images(?:/(?:brief|generate|upload|${UUID}(?:/(?:cancel|decision|media))?))?|ideas|tasks(?:/${UUID}(?:/(result|resume|events))?)?|approvals(?:/${UUID}/decision)?|usage|timeline|transcriptions(?:/${UUID}(?:/(cancel|resume))?)?|entity-types|entities(?:/${UUID}(?:/(relations|revisions|export))?)?|search|index/(status|rebuild)|conflicts))$`,
);
async function proxy(
  request: NextRequest,
  context: { params: Promise<{ path: string[] }> },
) {
  const { path } = await context.params;
  const endpoint = path.join("/");
  const output = new Headers({ "Cache-Control": "no-store" });
  if (!allowed.test(endpoint))
    return Response.json(
      { detail: "Sayfa bulunamadı." },
      { status: 404, headers: output },
    );
  const voice = endpoint === "v1/transcriptions" && request.method === "POST";
  const upload = endpoint === "v1/images/upload" && request.method === "POST";
  const limit = upload ? 6 * 1024 * 1024 : voice ? 3_000_000 : 600_000;
  if (endpoint.endsWith("/media")) {
    output.set("Cache-Control", "private, no-store");
    output.set("X-Content-Type-Options", "nosniff");
    output.set("Cross-Origin-Resource-Policy", "same-origin");
  }
  const headers = new Headers();
  for (const name of [
    "content-type",
    "cookie",
    "origin",
    "x-csrf-token",
    "idempotency-key",
  ]) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  try {
    let body: Uint8Array<ArrayBuffer> | undefined;
    if (request.method !== "GET" && request.method !== "HEAD" && request.body) {
      const reader = request.body.getReader();
      const chunks: Uint8Array[] = [];
      let size = 0;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > limit) {
          await reader.cancel();
          return Response.json(
            { detail: "İstek boyutu sınırı aşıldı." },
            { status: 413, headers: output },
          );
        }
        chunks.push(value);
      }
      body = new Uint8Array(size);
      let at = 0;
      for (const chunk of chunks) {
        body.set(chunk, at);
        at += chunk.byteLength;
      }
    }
    const upstream = process.env.API_INTERNAL_URL || "http://127.0.0.1:8000";
    const response = await fetch(
      `${upstream}/api/${endpoint}${request.nextUrl.search}`,
      {
        method: request.method,
        headers,
        redirect: "manual",
        cache: "no-store",
        body,
        signal: AbortSignal.timeout(15_000),
      },
    );
    for (const name of [
      "content-type",
      "retry-after",
      "x-request-id",
      "content-disposition",
    ]) {
      const value = response.headers.get(name);
      if (value) output.set(name, value);
    }
    for (const cookie of response.headers.getSetCookie())
      output.append("set-cookie", cookie);
    return new Response(response.body, {
      status: response.status,
      headers: output,
    });
  } catch {
    return Response.json(
      { detail: "Hizmete ulaşılamıyor. Lütfen tekrar deneyin." },
      { status: 503, headers: output },
    );
  }
}
export const GET = proxy;
export const POST = proxy;
