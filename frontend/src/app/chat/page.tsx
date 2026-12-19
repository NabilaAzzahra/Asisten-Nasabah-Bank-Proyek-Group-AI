'use client';

import { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';

import { api } from '@/lib/api';
import type { Me } from '@/lib/types';
import { Brand } from '@/components/Brand';
import { ChatShell } from '@/components/ChatShell';

export default function ChatPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let cancelled = false;
    api
      .me()
      .then((profile) => {
        if (!cancelled) setMe(profile);
      })
      .catch(() => {
        if (!cancelled) {
          setFailed(true);
          router.replace('/login');
        }
      });
    return () => {
      cancelled = true;
    };
  }, [router]);

  if (!me) {
    return (
      <div className="grid min-h-screen place-items-center">
        <div className="flex flex-col items-center gap-3">
          <Brand />
          <p className="text-[12px] text-slate-500">
            {failed ? 'Mengalihkan ke halaman masuk…' : 'Memuat profil demo…'}
          </p>
          <span className="h-1 w-24 overflow-hidden rounded-full bg-slate-200">
            <span className="block h-full w-1/2 animate-blink rounded-full bg-brand-500" />
          </span>
        </div>
      </div>
    );
  }

  return <ChatShell me={me} />;
}
