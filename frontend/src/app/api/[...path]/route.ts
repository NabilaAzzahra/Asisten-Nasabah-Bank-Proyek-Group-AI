import { NextResponse, type NextRequest } from 'next/server';

import { copyCookies, createClient } from '@/lib/supabase';

export const dynamic = 'force-dynamic';
export const runtime = 'nodejs';

const BACKEND = process.env.BACKEND_URL ?? 'http://localhost:8000';
const HOP_BY_HOP = new Set([
  'connection',
  'keep-alive',
  'transfer-encoding',
  'upgrade',
  'proxy-authenticate',
  'proxy-authorization',
  'te',
  'trailer',
  'host',
  'content-length',
]);

/**
 * Same-origin bridge to the FastAPI service.
 *
 * The browser only ever talks to this origin, so the HttpOnly session cookie
 * works without CORS, and the backend port stays private in the deployment.
 * The Supabase access token is read server-side and sent as a Bearer header;
 * any client-supplied Authorization is dropped. Browser cookies (which hold the
 * Supabase token) never reach FastAPI. The body is forwarded as a stream, so
 * SSE tokens pass through unbuffered.
 */
async function proxy(request: NextRequest, path: string[]) {
  const url = new URL(request.url);
  const target = `${BACKEND}/api/${path.join('/')}${url.search}`;

  const { supabase, response: sessionResponse } = createClient(request);
  // getSession() refreshes an expired token and records the rotated cookies on
  // `sessionResponse`; the proxy attaches them so the refresh survives the trip.
  const { data } = await supabase.auth.getSession();

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    const name = key.toLowerCase();
    if (!HOP_BY_HOP.has(name) && name !== 'authorization' && name !== 'cookie') {
      headers.set(key, value);
    }
  });
  if (data.session) {
    headers.set('authorization', `Bearer ${data.session.access_token}`);
  }

  const init: RequestInit & { duplex?: 'half' } = {
    method: request.method,
    headers,
    redirect: 'manual',
    cache: 'no-store',
  };
  if (request.method !== 'GET' && request.method !== 'HEAD') {
    init.body = request.body;
    init.duplex = 'half';
  }

  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    return Response.json(
      {
        error: {
          code: 'backend_unreachable',
          message: 'Layanan sedang tidak tersedia. Coba lagi sebentar lagi.',
        },
      },
      { status: 502 },
    );
  }

  const responseHeaders = new Headers();
  upstream.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase()) && key.toLowerCase() !== 'set-cookie') {
      responseHeaders.set(key, value);
    }
  });

  // getSetCookie keeps multiple cookies separate; a single header join would
  // corrupt them.
  const cookies =
    typeof upstream.headers.getSetCookie === 'function'
      ? upstream.headers.getSetCookie()
      : [];
  for (const cookie of cookies) responseHeaders.append('set-cookie', cookie);

  const out = new NextResponse(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
  copyCookies(sessionResponse, out);
  return out;
}

export async function GET(request: NextRequest, ctx: { params: { path: string[] } }) {
  return proxy(request, ctx.params.path);
}
export async function POST(request: NextRequest, ctx: { params: { path: string[] } }) {
  return proxy(request, ctx.params.path);
}
export async function PUT(request: NextRequest, ctx: { params: { path: string[] } }) {
  return proxy(request, ctx.params.path);
}
export async function DELETE(request: NextRequest, ctx: { params: { path: string[] } }) {
  return proxy(request, ctx.params.path);
}
