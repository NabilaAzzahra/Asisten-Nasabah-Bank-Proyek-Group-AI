'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';

import { api, streamChat, UnauthorizedError } from '@/lib/api';
import type { ChatMessage, HeldProduct, Me, Source, StreamEvent } from '@/lib/types';
import { clsx } from '@/lib/clsx';
import { Brand, DisclaimerBanner } from './Brand';
import { Composer } from './Composer';
import { MessageList } from './MessageList';
import { ProfilePanel } from './ProfilePanel';
import { SourceDrawer } from './SourceDrawer';
import { StarterQuestions } from './StarterQuestions';

const GREETING = 'Selamat datang. Saya Nusa, asisten produk Bank Nusantara Mandiri.';

// A discontinued Product keeps its Holding, but its questions only get a
// status answer, so leave them out of every question list.
const askable = (products: HeldProduct[]) =>
  products.filter((product) => product.catalog_status !== 'discontinued');

export function ChatShell({ me }: { me: Me }) {
  const router = useRouter();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [pending, setPending] = useState(false);
  const [drawer, setDrawer] = useState<{ sources: Source[]; index: number } | null>(
    null,
  );
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [activeSlug, setActiveSlug] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const messagesRef = useRef<ChatMessage[]>([]);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  useEffect(() => {
    messagesRef.current = messages;
  }, [messages]);

  useEffect(() => {
    const node = scrollRef.current;
    if (!node) return;
    node.scrollTo({ top: node.scrollHeight, behavior: 'smooth' });
  }, [messages]);

  const update = useCallback((id: string, patch: Partial<ChatMessage>) => {
    setMessages((previous) =>
      previous.map((message) =>
        message.id === id ? { ...message, ...patch } : message,
      ),
    );
  }, []);

  const append = useCallback((id: string, chunk: string) => {
    setMessages((previous) =>
      previous.map((message) =>
        message.id === id ? { ...message, text: message.text + chunk } : message,
      ),
    );
  }, []);

  const signOut = useCallback(async () => {
    setSigningOut(true);
    try {
      await api.logout();
    } finally {
      router.replace('/login');
      router.refresh();
    }
  }, [router]);

  const send = useCallback(
    async (question: string) => {
      const trimmed = question.trim();
      if (!trimmed || pending) return;

      setSidebarOpen(false);
      setNotice(null);
      setPending(true);

      const history = messagesRef.current
        .filter((message) => message.status !== 'error' && message.text)
        .slice(-8)
        .map(({ role, text }) => ({ role, text }));

      const assistantId = makeId();
      setMessages((previous) => [
        ...previous,
        { id: makeId(), role: 'user', text: trimmed, status: 'done' },
        {
          id: assistantId,
          role: 'assistant',
          text: '',
          status: 'streaming',
        },
      ]);

      try {
        await streamChat(trimmed, history, {
          onEvent: (event: StreamEvent) => {
            if (!mounted.current) return;
            if (event.type === 'meta') {
              update(assistantId, {
                kind: event.kind,
                sources: event.sources,
                status: 'streaming',
              });
              if (event.matched_products.length > 0) {
                setActiveSlug(event.matched_products[0]);
              }
            } else if (event.type === 'delta') {
              append(assistantId, event.text);
            } else if (event.type === 'done') {
              update(assistantId, {
                kind: event.kind,
                citationsValid: event.citations_valid,
                hasGap: event.has_gap,
                status: 'done',
              });
            } else if (event.type === 'error') {
              update(assistantId, {
                status: 'error',
                error: event.message,
              });
            }
          },
        });
      } catch (error) {
        if (error instanceof UnauthorizedError) {
          router.replace('/login');
          return;
        }
        if (!mounted.current) return;
        update(assistantId, {
          status: 'error',
          error:
            error instanceof Error
              ? error.message
              : 'Gagal menghubungi Nusa. Silakan coba lagi.',
        });
        setNotice('Koneksi ke Nusa terputus. Silakan coba lagi.');
      } finally {
        if (mounted.current) setPending(false);
      }
    },
    [append, pending, router, update],
  );

  const openSource = (sources: Source[], index: number) => {
    setDrawer({ sources, index });
  };

  const reset = () => {
    setMessages([]);
    setActiveSlug(null);
    setNotice(null);
  };

  return (
    <div className="flex h-screen overflow-hidden">
      {/* Sidebar — desktop */}
      <aside className="hidden w-[290px] shrink-0 flex-col border-r border-slate-200 bg-paper/80 px-3.5 py-4 lg:flex">
        <div className="px-1">
          <Brand />
        </div>
        <div className="mt-4 flex-1 space-y-4 overflow-y-auto pr-0.5">
          <ProfilePanel
            name={me.user.name}
            email={me.user.email}
            products={me.products}
            onSignOut={signOut}
            signingOut={signingOut}
            admin={me.user.role === 'analyst'}
          />
          <div>
            <h2 className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Pertanyaan populer
            </h2>
            <StarterQuestions
              products={askable(me.products)}
              activeSlug={activeSlug}
              onAsk={send}
              disabled={pending}
            />
          </div>
        </div>
        <DisclaimerBanner className="mt-3" />
      </aside>

      {/* Sidebar — mobile drawer */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-30 flex lg:hidden">
          <div
            className="absolute inset-0 bg-ink/30"
            onClick={() => setSidebarOpen(false)}
            aria-hidden
          />
          <aside className="relative z-40 flex h-full w-[85%] max-w-[320px] flex-col border-r border-slate-200 bg-paper px-3.5 py-4">
            <div className="flex items-center justify-between px-1">
              <Brand />
              <button
                type="button"
                onClick={() => setSidebarOpen(false)}
                className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-200/60"
                aria-label="Tutup menu"
              >
                ✕
              </button>
            </div>
            <div className="mt-4 flex-1 space-y-4 overflow-y-auto">
              <ProfilePanel
                name={me.user.name}
                email={me.user.email}
                products={me.products}
                onSignOut={signOut}
                signingOut={signingOut}
                admin={me.user.role === 'analyst'}
              />
              <div>
                <h2 className="mb-2 px-1 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  Pertanyaan populer
                </h2>
                <StarterQuestions
                  products={askable(me.products)}
                  activeSlug={activeSlug}
                  onAsk={send}
                  disabled={pending}
                />
              </div>
            </div>
            <DisclaimerBanner className="mt-3" />
          </aside>
        </div>
      )}

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col bg-paper">
        <header className="flex items-center justify-between gap-3 border-b border-slate-200 bg-white/85 px-3.5 py-2.5 backdrop-blur">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="grid h-8 w-8 place-items-center rounded-lg text-slate-600 hover:bg-slate-100 lg:hidden"
              aria-label="Buka menu"
            >
              ☰
            </button>
            <div className="lg:hidden">
              <Brand compact />
            </div>
            <div className="hidden lg:block">
              <h1 className="text-sm font-semibold leading-tight">
                Asisten Produk BNS
              </h1>
              <p className="text-[11px] text-slate-500">
                Jawaban bersumber dari katalog demo, dengan sitasi.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <span className="hidden items-center gap-1.5 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-800 sm:flex">
              <span className="h-1.5 w-1.5 rounded-full bg-emerald-500" />
              Demo aktif
            </span>
            {messages.length > 0 && (
              <button
                type="button"
                onClick={reset}
                className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 transition-colors hover:border-slate-300 hover:text-ink"
              >
                Bersihkan
              </button>
            )}
          </div>
        </header>

        <div ref={scrollRef} className="flex-1 overflow-y-auto">
          <div className="mx-auto w-full max-w-3xl px-4 py-6">
            {notice && (
              <div className="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-800">
                {notice}
              </div>
            )}

            {messages.length === 0 ? (
              <EmptyState me={me} onAsk={send} disabled={pending} />
            ) : (
              <MessageList
                messages={messages}
                onCitation={openSource}
                onOpenSources={(sources, index = 1) => openSource(sources, index)}
              />
            )}
          </div>
        </div>

        <div className="border-t border-slate-200 bg-paper/90 px-3 py-3 backdrop-blur sm:px-4">
          <div className="mx-auto w-full max-w-3xl">
            <Composer
              onSend={send}
              disabled={pending}
              placeholder={
                pending
                  ? 'Nusa sedang menyiapkan jawaban…'
                  : 'Tanya tentang produk BNS, misalnya biaya atau syarat…'
              }
            />
            <div className="mt-2 flex items-center justify-between gap-3 px-1">
              <p className="text-[10px] text-slate-400">
                Nusa dapat keliru. Selalu periksa kutipan sumber. Tidak untuk
                nasihat keuangan.
              </p>
              <Link
                href="/tentang"
                className="shrink-0 text-[10px] text-slate-400 hover:text-brand-600"
              >
                Tentang demo
              </Link>
            </div>
          </div>
        </div>
      </div>

      {drawer && (
        <SourceDrawer
          sources={drawer.sources}
          selected={drawer.index}
          onSelect={(index) => setDrawer({ ...drawer, index })}
          onClose={() => setDrawer(null)}
        />
      )}
    </div>
  );
}

function EmptyState({
  me,
  onAsk,
  disabled,
}: {
  me: Me;
  onAsk: (question: string) => void;
  disabled: boolean;
}) {
  const suggestions = askable(me.products)
    .flatMap((product) => product.starter_questions.slice(0, 2))
    .slice(0, 4);

  return (
    <div className="animate-fade-up pt-2">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-brand-600">
        Bank Nusantara Mandiri · Demo
      </p>
      <h2 className="mt-2 text-2xl font-semibold tracking-tight text-ink sm:text-[1.7rem]">
        {GREETING}
      </h2>
      <p className="mt-2 max-w-xl text-sm leading-relaxed text-slate-600">
        Halo, {firstName(me.user.name)}. Saya bisa menjelaskan fitur, biaya,
        syarat, dan simulasi produk yang Anda miliki — selalu dengan kutipan dari
        katalog. Saya tidak dapat mengakses saldo, memproses transaksi, atau
        memberi rekomendasi investasi.
      </p>

      <div className="mt-5 grid gap-2.5 sm:grid-cols-2">
        {suggestions.map((question) => (
          <button
            key={question}
            type="button"
            disabled={disabled}
            onClick={() => onAsk(question)}
            className={clsx(
              'group rounded-xl border border-slate-200 bg-white px-3.5 py-3 text-left text-[12.5px] leading-snug text-slate-700 shadow-sm transition-all',
              'hover:-translate-y-0.5 hover:border-brand-500/40 hover:shadow disabled:cursor-not-allowed disabled:opacity-60',
            )}
          >
            <span className="mr-1.5 text-slate-300 transition-colors group-hover:text-brand-500">
              ›
            </span>
            {question}
          </button>
        ))}
      </div>

      <div className="mt-6 rounded-xl border border-slate-200 bg-white/70 p-3.5">
        <h3 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Yang bisa Nusa bantu
        </h3>
        <ul className="mt-2 grid gap-1.5 text-[12px] text-slate-600 sm:grid-cols-2">
          <li>• Biaya administrasi, iuran, dan denda</li>
          <li>• Syarat dan dokumen pengajuan</li>
          <li>• Suku bunga, limit, dan tenor</li>
          <li>• Perbandingan dua produk dalam tabel</li>
        </ul>
      </div>
    </div>
  );
}

function firstName(name: string): string {
  return name.trim().split(/\s+/)[0] ?? name;
}

function makeId(): string {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  return `m_${Math.random().toString(36).slice(2)}`;
}
