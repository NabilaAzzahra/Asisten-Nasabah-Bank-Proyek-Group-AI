'use client';

import { useEffect } from 'react';
import type { Source } from '@/lib/types';
import { clsx } from '@/lib/clsx';

export function SourceDrawer({
  sources,
  selected,
  onSelect,
  onClose,
}: {
  sources: Source[];
  selected: number | null;
  onSelect: (index: number) => void;
  onClose: () => void;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  if (sources.length === 0) return null;
  const current = sources.find((source) => source.index === selected) ?? sources[0];

  return (
    <>
      <div
        className="fixed inset-0 z-30 bg-ink/20 backdrop-blur-[1px] lg:hidden"
        onClick={onClose}
        aria-hidden
      />
      <aside
        className="fixed inset-y-0 right-0 z-40 flex w-full max-w-md flex-col border-l border-slate-200 bg-white shadow-2xl"
        aria-label="Sumber jawaban"
      >
        <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold">Sumber jawaban</h2>
            <p className="text-[11px] text-slate-500">
              Kutipan katalog yang dipakai Nusa.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="grid h-8 w-8 place-items-center rounded-lg text-slate-500 hover:bg-slate-100 hover:text-ink"
            aria-label="Tutup sumber"
          >
            ✕
          </button>
        </header>

        <div className="flex gap-1.5 overflow-x-auto border-b border-slate-100 px-4 py-2.5">
          {sources.map((source) => (
            <button
              key={source.id}
              type="button"
              onClick={() => onSelect(source.index)}
              className={clsx(
                'grid h-7 w-7 shrink-0 place-items-center rounded-lg text-xs font-semibold transition-colors',
                source.index === current.index
                  ? 'bg-brand-600 text-white'
                  : 'bg-slate-100 text-slate-600 hover:bg-slate-200',
              )}
              aria-label={`Sumber ${source.index}`}
            >
              {source.index}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto px-4 py-4">
          <div className="mb-1 flex flex-wrap items-center gap-1.5">
            <span className="rounded-md bg-brand-50 px-1.5 py-0.5 text-[10px] font-semibold text-brand-700">
              [{current.index}]
            </span>
            <h3 className="text-sm font-semibold leading-tight">{current.product}</h3>
          </div>
          <p className="mb-3 text-[11px] text-slate-500">
            Bagian <span className="font-medium text-slate-700">{current.section}</span>
            {current.effective_date ? ` · berlaku ${formatDate(current.effective_date)}` : ''}
          </p>

          {current.status === 'discontinued' && (
            <p className="mb-3 rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
              Produk ini sudah dihentikan untuk pembukaan baru.
            </p>
          )}

          <div className="whitespace-pre-line rounded-xl border border-slate-200 bg-slate-50/60 p-3 text-[12.5px] leading-relaxed text-slate-700">
            {current.text}
          </div>

          <p className="mt-3 text-[10px] leading-snug text-slate-400">
            Kutipan ini berasal dari katalog demo yang ditulis khusus untuk
            aplikasi ini, bukan dari brosur bank nyata.
          </p>
        </div>
      </aside>
    </>
  );
}

function formatDate(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat('id-ID', {
    day: 'numeric',
    month: 'long',
    year: 'numeric',
  }).format(date);
}
