/**
 * Passes /api/* on to the FastAPI backend.
 *
 * The browser only ever talks to this site, so the session cookie is first-party and there is no CORS to configure.
 * BACKEND_URL is read at run time, so one build works in every environment. NEXT_PUBLIC_API_URL is its older name, which
 * existing deployments still set.
 */
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const FORWARD = ["accept", "content-type", "cookie", "user-agent"];
const DROP = ["content-encoding", "content-length", "transfer-encoding", "connection", "keep-alive"];

function backendUrl(): string {
  const url = process.env.BACKEND_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";
  return (url.includes("://") ? url : `https://${url}`).replace(/\/$/, "");
}

async function proxy(request: NextRequest): Promise<Response> {
  const headers = new Headers();
  for (const name of FORWARD) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const visitor = request.headers.get("x-forwarded-for")?.split(",")[0].trim();
  if (visitor) headers.set("x-synaptiq-client-ip", visitor);

  const { pathname, search } = request.nextUrl;
  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  let answer: Response;
  try {
    answer = await fetch(`${backendUrl()}${pathname}${search}`, {
      method: request.method,
      headers,
      body: hasBody ? request.body : undefined,
      redirect: "manual",
      cache: "no-store",
      // Needed to stream an upload through instead of holding it in memory
      ...(hasBody ? { duplex: "half" } : {}),
    } as RequestInit);
  } catch (error) {
    console.error(`${request.method} ${pathname}: the backend did not answer`, error);
    return Response.json(
      { detail: "The server is not answering. It may be starting up, so please try again in a minute." },
      { status: 502 },
    );
  }
  const passed = new Headers(answer.headers);
  for (const name of DROP) passed.delete(name);
  return new Response(answer.body, { status: answer.status, headers: passed });
}

export { proxy as DELETE, proxy as GET, proxy as POST, proxy as PUT };
