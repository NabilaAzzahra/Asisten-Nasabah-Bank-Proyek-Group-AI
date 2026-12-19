import { createServerClient } from '@supabase/ssr';
import { NextResponse, type NextRequest } from 'next/server';

const SUPABASE_URL = process.env.SUPABASE_URL ?? 'http://127.0.0.1:54321';
const SUPABASE_ANON_KEY = process.env.SUPABASE_ANON_KEY ?? '';

type CookieToSet = {
  name: string;
  value: string;
  options?: Record<string, unknown>;
};

/**
 * Server-side Supabase client bound to this request/response.
 *
 * Cookies are forced HttpOnly, so the browser never sees the access or refresh
 * token. Only the Next server (route handlers, middleware) can read them.
 */
export function createClient(request: NextRequest) {
  if (!SUPABASE_ANON_KEY) {
    throw new Error('SUPABASE_ANON_KEY is not set');
  }

  const response = NextResponse.next({ request });

  const supabase = createServerClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll: (cookies: CookieToSet[]) => {
        for (const { name, value } of cookies) request.cookies.set(name, value);
        for (const { name, value, options } of cookies) {
          response.cookies.set(name, value, { ...options, httpOnly: true });
        }
      },
    },
  });

  return { supabase, response };
}

export function copyCookies(from: NextResponse, to: NextResponse) {
  for (const cookie of from.cookies.getAll()) to.cookies.set(cookie);
}

export function json(
  response: NextResponse,
  body: unknown,
  status = 200,
): NextResponse {
  const out = NextResponse.json(body, { status });
  copyCookies(response, out);
  return out;
}

export function authMessage(message: string): string {
  if (/invalid login credentials/i.test(message)) {
    return 'Email atau kata sandi salah.';
  }
  if (/already registered|already exists/i.test(message)) {
    return 'Email sudah terdaftar.';
  }
  if (/password/i.test(message)) {
    return 'Kata sandi tidak memenuhi syarat.';
  }
  return message;
}
