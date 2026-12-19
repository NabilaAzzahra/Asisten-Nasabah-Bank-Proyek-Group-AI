import { NextResponse, type NextRequest } from 'next/server';

import { authMessage, createClient, json } from '@/lib/supabase';

export async function POST(request: NextRequest) {
  const { email, password } = await request.json().catch(() => ({}));
  if (typeof email !== 'string' || typeof password !== 'string') {
    return NextResponse.json(
      { error: { message: 'Email dan kata sandi wajib diisi.' } },
      { status: 400 },
    );
  }

  const { supabase, response } = createClient(request);
  const { error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) {
    return json(response, { error: { message: authMessage(error.message) } }, 400);
  }

  return json(response, { ok: true });
}
