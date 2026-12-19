'use client';

import type { ChatMessage, Source } from '@/lib/types';
import { clsx } from '@/lib/clsx';
import { Markdown } from './Markdown';

export function MessageList({
  messages,
  onCitation,
  onOpenSources,
}: {
  messages: ChatMessage[];
  onCitation: (sources: Source[], index: number) => void;
  onOpenSources: (sources: Source[], index?: number) => void;
}) {
  return (
    <div className="space-y-5">
      {messages.map((message) =>
        message.role === 'user' ? (
          <UserMessage key={message.id} text={message.text} />
        ) : (
          <AssistantMessage
            key={message.id}
            message={message}
            onCitation={(index) => onCitation(message.sources ?? [], index)}
            onOpenSources={() => onOpenSources(message.sources ?? [], 1)}
          />
        ),
      )}
    </div>
  );
}

function UserMessage({ text }: { text: string }) {
  return (
    <div className="flex animate-fade-up justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-br-md bg-ink px-4 py-2.5 text-[0.9rem] leading-relaxed text-white shadow-sm">
        {text}
      </div>
    </div>
  );
}

function AssistantMessage({
  message,
  onCitation,
  onOpenSources,
}: {
  message: ChatMessage;
  onCitation: (index: number) => void;
  onOpenSources: () => void;
}) {
  const isRefusal = message.kind === 'refused';
  const isUnsupported = message.kind === 'unsupported';
  const sources = message.sources ?? [];

  return (
    <div className="flex animate-fade-up gap-3">
      <span
        aria-hidden
        className={clsx(
          'mt-0.5 grid h-7 w-7 shrink-0 place-items-center rounded-lg text-[11px] font-bold',
          isRefusal
            ? 'bg-amber-100 text-amber-700'
            : isUnsupported
              ? 'bg-slate-200 text-slate-600'
              : 'bg-ink text-white',
        )}
      >
        N
      </span>

      <div className="min-w-0 flex-1">
        <div
          className={clsx(
            'rounded-2xl rounded-tl-md border px-4 py-3 shadow-sm',
            isRefusal
              ? 'border-amber-200 bg-amber-50'
              : isUnsupported
                ? 'border-slate-200 bg-slate-50'
                : 'border-slate-200 bg-white',
          )}
        >
          {message.status === 'error' ? (
            <p className="text-sm text-rose-700">
              {message.error ?? 'Terjadi kesalahan. Silakan coba lagi.'}
            </p>
          ) : (
            <>
              {message.text ? (
                <Markdown
                  text={message.text}
                  sourceCount={sources.length}
                  onCitation={onCitation}
                />
              ) : (
                <div className="flex items-center gap-1.5 py-0.5 text-sm text-slate-400">
                  <span className="h-1.5 w-1.5 animate-blink rounded-full bg-slate-400" />
                  Nusa sedang membaca katalog…
                </div>
              )}

              {message.status === 'streaming' && message.text && (
                <span
                  aria-hidden
                  className="ml-0.5 inline-block h-4 w-[2px] animate-blink bg-slate-400 align-middle"
                />
              )}
            </>
          )}

          {isRefusal && (
            <p className="mt-2 border-t border-amber-200/70 pt-2 text-[11px] text-amber-900">
              Pertanyaan di luar cakupan demo. Nusa hanya membahas informasi
              produk, bukan data rekening atau transaksi.
            </p>
          )}
          {isUnsupported && (
            <p className="mt-2 border-t border-slate-200 pt-2 text-[11px] text-slate-500">
              Tidak ada bagian katalog yang cukup relevan untuk dijawab.
            </p>
          )}
        </div>

        {message.status === 'done' &&
          message.kind === 'answer' &&
          !message.citationsValid && (
            <p className="mt-1.5 px-1 text-[11px] text-amber-700">
              Jawaban ini tidak memuat sitasi yang valid. Mohon verifikasi manual
              sebelum dipakai.
            </p>
          )}

        {sources.length > 0 && message.status !== 'error' && (
          <div className="mt-2 flex flex-wrap items-center gap-1.5 px-1">
            <span className="text-[10px] uppercase tracking-wider text-slate-400">
              Sumber
            </span>
            {sources.map((source) => (
              <button
                key={source.id}
                type="button"
                onClick={() => onCitation(source.index)}
                className="rounded-md border border-slate-200 bg-white px-1.5 py-0.5 text-[10.5px] text-slate-600 transition-colors hover:border-brand-500/40 hover:text-brand-700"
                title={`${source.product} — ${source.section}`}
              >
                [{source.index}] {source.product}
              </button>
            ))}
            <button
              type="button"
              onClick={onOpenSources}
              className="ml-0.5 text-[10.5px] font-medium text-brand-600 hover:underline"
            >
              Lihat kutipan
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
