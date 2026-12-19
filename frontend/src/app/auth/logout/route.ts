import type { NextRequest } from 'next/server';

import { createClient, json } from '@/lib/supabase';

export async function POST(request: NextRequest) {
  const { supabase, response } = createClient(request);
  await supabase.auth.signOut();
  return json(response, { ok: true });
}
