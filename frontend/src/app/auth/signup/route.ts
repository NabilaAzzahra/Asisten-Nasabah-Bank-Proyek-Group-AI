import { NextResponse, type NextRequest } from 'next/server';

import { authMessage, createClient, json } from '@/lib/supabase';

export async function POST(request: NextRequest) {
  const { name, email, password } = await request.json().catch(() => ({}));
  if (
    typeof name !== 'string' ||
    !name.trim() ||
    typeof email !== 'string' ||
    typeof password !== 'string'
  ) {
    return NextResponse.json(
      { error: { message: 'Nama, email, dan kata sandi wajib diisi.' } },
      { status: 400 },
    );
  }
  if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
    return NextResponse.json(
      { error: { message: 'Kata sandi minimal 8 karakter, huruf dan angka.' } },
      { status: 400 },
    );
  }

  const { supabase, response } = createClient(request);
  const { data, error } = await supabase.auth.signUp({
    email,
    password,
    options: { data: { name: name.trim() } },
  });
  if (error) {
    return json(response, { error: { message: authMessage(error.message) } }, 400);
  }
  if (!data.session) {
    return json(
      response,
      { error: { message: 'Pendaftaran gagal membuat sesi.' } },
      400,
    );
  }

  return json(response, { ok: true });
}
