import { NextRequest, NextResponse } from "next/server";
import { readFile } from "node:fs/promises";
import path from "node:path";

/**
 * Same-origin backend proxy for the Projukti Reels dashboard.
 *
 * The browser talks to /backend/api/... here; this route forwards to the
 * FastAPI backend on NEXT_PUBLIC_API_URL (or 127.0.0.1:8000) and adds the
 * studio API token from the environment or the shared out/secrets file, so
 * token material never lives in browser JavaScript. SSE streams are passed
 * through raw so the live-jobs bar keeps working without polling.
 */

const API_BASE = (process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

let tokenCache: string | null | undefined;

async function resolveToken(): Promise<string | null> {
  if (tokenCache !== undefined) return tokenCache;
  const env = process.env.STUDIO_API_TOKEN?.trim();
  if (env) {
    tokenCache = env;
    return tokenCache;
  }
  const candidates = [
    path.join(process.cwd(), "..", "out", "secrets", "studio_api_token"),
    path.join(process.cwd(), "out", "secrets", "studio_api_token"),
  ];
  for (const candidate of candidates) {
    try {
      const value = (await readFile(candidate, "utf8")).trim();
      if (value) {
        tokenCache = value;
        return tokenCache;
      }
    } catch {
      // try next candidate
    }
  }
  tokenCache = null;
  return tokenCache;
}

async function proxy(req: NextRequest, segments: string[]): Promise<Response> {
  const cleanSegments = segments[0] === "api" ? segments.slice(1) : segments;
  const resource = cleanSegments.map((s) => encodeURIComponent(s)).join("/");
  const target = new URL(`${API_BASE}/api/${resource}`);
  req.nextUrl.searchParams.forEach((value, key) => target.searchParams.set(key, value));

  const headers = new Headers();
  for (const name of ["content-type", "accept", "if-none-match"]) {
    const value = req.headers.get(name);
    if (value) headers.set(name, value);
  }
  const token = await resolveToken();
  if (token) headers.set("authorization", `Bearer ${token}`);

  const wantsStream =
    (req.headers.get("accept") ?? "").includes("text/event-stream") ||
    String(req.nextUrl.pathname).includes("/jobs/stream");

const upstream = await fetch(target, {
    method: req.method,
    headers,
    cache: "no-store",
  });

  const responseHeaders = new Headers();
  for (const name of ["content-type", "cache-control", "etag", "x-accel-buffering"]) {
    const value = upstream.headers.get(name);
    if (value) responseHeaders.set(name, value);
  }

  const ctype = (upstream.headers.get("content-type") ?? "").toLowerCase();
  if (wantsStream || ctype.includes("text/event-stream")) {
    return new Response(upstream.body, {
      status: upstream.status,
      headers: responseHeaders,
    });
  }

  if (
    ctype.startsWith("image/") ||
    ctype.startsWith("video/") ||
    ctype.startsWith("audio/") ||
    ctype.includes("octet-stream")
  ) {
    const buf = await upstream.arrayBuffer();
    return new NextResponse(buf, {
      status: upstream.status,
      headers: responseHeaders,
    });
  }

  const text = await upstream.text();
  return new NextResponse(text, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

export const dynamic = "force-dynamic";

type Segments = { params: Promise<{ path?: string[] }> };

export async function GET(req: NextRequest, ctx: Segments) {
  const { path = [] } = await ctx.params;
  return proxy(req, path);
}

export async function POST(req: NextRequest, ctx: Segments) {
  const { path = [] } = await ctx.params;
  return proxy(req, path);
}

export async function PUT(req: NextRequest, ctx: Segments) {
  const { path = [] } = await ctx.params;
  return proxy(req, path);
}

export async function PATCH(req: NextRequest, ctx: Segments) {
  const { path = [] } = await ctx.params;
  return proxy(req, path);
}

export async function DELETE(req: NextRequest, ctx: Segments) {
  const { path = [] } = await ctx.params;
  return proxy(req, path);
}
