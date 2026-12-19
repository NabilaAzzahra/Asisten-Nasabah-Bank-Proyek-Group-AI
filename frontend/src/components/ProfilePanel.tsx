import Link from 'next/link';

import type { HeldProduct } from '@/lib/types';

const CATEGORY_LABEL: Record<string, string> = {
  tabungan: 'Tabungan',
  deposito: 'Deposito',
  kpr: 'KPR',
  kta: 'Kredit',
  kartu_kredit: 'Kartu Kredit',
  asuransi: 'Asuransi',
  layanan: 'Layanan',
};

export function ProfilePanel({
  name,
  email,
  products,
  onSignOut,
  signingOut = false,
  admin = false,
}: {
  name: string;
  email: string;
  products: HeldProduct[];
  onSignOut: () => void;
  signingOut?: boolean;
  admin?: boolean;
}) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Profil Saya
        </h2>
        <button
          type="button"
          onClick={onSignOut}
          disabled={signingOut}
          className="rounded-md px-1.5 py-0.5 text-[11px] font-medium text-slate-500 transition-colors hover:bg-slate-100 hover:text-ink disabled:opacity-50"
        >
          {signingOut ? 'Keluar…' : 'Keluar'}
        </button>
      </div>

      <div className="flex items-center gap-2.5">
        <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-bold text-brand-600">
          {initials(name)}
        </span>
        <div className="min-w-0">
          <p className="truncate text-[13px] font-semibold leading-tight">{name}</p>
          <p className="truncate text-[11px] text-slate-500">{email}</p>
        </div>
      </div>

      <div className="mt-3 border-t border-slate-100 pt-3">
        <p className="mb-1.5 text-[10px] font-medium uppercase tracking-wider text-slate-400">
          Produk Anda ({products.length})
        </p>
        <ul className="space-y-1">
          {products.map((product) => (
            <li
              key={product.slug}
              className="flex items-center justify-between gap-2 text-[11.5px]"
            >
              <span className="min-w-0 truncate text-slate-700">
                {product.product}
              </span>
              {product.catalog_status === 'discontinued' && (
                <span className="shrink-0 rounded bg-slate-100 px-1 text-[9px] font-medium uppercase tracking-wide text-slate-500">
                  Dihentikan
                </span>
              )}
              <span className="shrink-0 font-mono text-[10px] text-slate-400">
                {product.account_masked}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[10px] leading-snug text-slate-400">
          Data rekening pada demo ini dibuat otomatis dan tidak nyata.
        </p>
        {admin && (
          <Link
            href="/admin"
            className="mt-2 inline-block rounded-md text-[11px] font-medium text-brand-600 hover:text-brand-700"
          >
            Panel analis →
          </Link>
        )}
      </div>
    </section>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/).slice(0, 2);
  return parts.map((part) => part[0]?.toUpperCase() ?? '').join('') || '?';
}

export { CATEGORY_LABEL };
