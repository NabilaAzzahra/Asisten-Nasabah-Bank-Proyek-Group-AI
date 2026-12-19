import { clsx } from '@/lib/clsx';

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    <div className="flex items-center gap-2.5">
      <span className="grid h-9 w-9 place-items-center rounded-xl bg-ink text-sm font-bold text-white shadow-sm">
        N
      </span>
      <span className="leading-tight">
        <span className="block text-sm font-semibold tracking-tight">Nusa</span>
        {!compact && (
          <span className="block text-[11px] text-slate-500">
            Bank Nusantara Mandiri
          </span>
        )}
      </span>
    </div>
  );
}

export function DisclaimerBanner({ className }: { className?: string }) {
  return (
    <div
      className={clsx(
        'flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] leading-relaxed text-amber-900',
        className,
      )}
      role="note"
    >
      <span aria-hidden className="mt-px font-bold">
        !
      </span>
      <span>
        Demo — seluruh produk, angka, dan data bersifat <strong>fiktif</strong>.
        Bukan penawaran bank mana pun dan tidak memuat data nasabah nyata.
      </span>
    </div>
  );
}
