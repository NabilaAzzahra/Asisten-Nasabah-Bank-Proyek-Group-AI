import { NextResponse, type NextRequest } from 'next/server';

import { copyCookies, createClient } from '@/lib/supabase';

export async function middleware(request: NextRequest) {
  const { supabase, response } = createClient(request);
  // Refreshes an expired token and rotates the HttpOnly cookies.
  const { data } = await supabase.auth.getUser();

  if (request.nextUrl.pathname.startsWith('/admin')) {
    const user = data.user;
    if (!user) {
      const redirect = NextResponse.redirect(new URL('/login', request.url));
      copyCookies(response, redirect);
      return redirect;
    }
  }

  return response;
}

export const config = {
  matcher: [
    '/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)',
  ],
};
