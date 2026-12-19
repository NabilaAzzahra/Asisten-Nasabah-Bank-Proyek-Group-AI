'use client';

import { useEffect, useRef, useState } from 'react';
import { clsx } from '@/lib/clsx';
import { Spinner } from './Spinner';

export function Composer({
  onSend,
  disabled,
  placeholder,
}: {
  onSend: (question: string) => void;
  disabled: boolean;
  placeholder: string;
}) {
  const [value, setValue] = useState('');
  const areaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    const area = areaRef.current;
    if (!area) return;
    area.style.height = 'auto';
    area.style.height = `${Math.min(area.scrollHeight, 160)}px`;
  }, [value]);

  const submit = () => {
    const question = value.trim();
    if (!question || disabled) return;
    onSend(question);
    setValue('');
  };

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-2 shadow-sm focus-within:border-brand-500/40 focus-within:ring-2 focus-within:ring-brand-500/10">
      <div className="flex items-end gap-2">
        <textarea
          ref={areaRef}
          rows={1}
          value={value}
          disabled={disabled}
          onChange={(event) => setValue(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter' && !event.shiftKey) {
              event.preventDefault();
              submit();
            }
          }}
          placeholder={placeholder}
          aria-label="Tulis pertanyaan"
          className="max-h-40 min-h-[38px] w-full resize-none bg-transparent px-2.5 py-2 text-sm leading-relaxed outline-none placeholder:text-slate-400 disabled:opacity-60"
        />
        <button
          type="button"
          onClick={submit}
          disabled={disabled || !value.trim()}
          className={clsx(
            'mb-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl text-white transition-all',
            disabled || !value.trim()
              ? 'cursor-not-allowed bg-slate-300'
              : 'bg-ink hover:bg-brand-600',
          )}
          aria-label="Kirim pertanyaan"
        >
          {disabled ? (
            <Spinner className="h-4 w-4" />
          ) : (
            <svg viewBox="0 0 20 20" className="h-4 w-4" aria-hidden>
              <path
                d="M3.4 2.6a.8.8 0 0 1 1.1-.3l11.6 7a.8.8 0 0 1 0 1.4l-11.6 7a.8.8 0 0 1-1.1-1.1l2.1-5.6-2.1-5.6a.8.8 0 0 1 0-.8Z"
                fill="currentColor"
              />
            </svg>
          )}
        </button>
      </div>
      <p className="px-2.5 pb-1 pt-1 text-[10px] text-slate-400">
        Enter untuk kirim · Shift+Enter baris baru. Nusa hanya menjawab informasi
        produk dari katalog demo.
      </p>
    </div>
  );
}
