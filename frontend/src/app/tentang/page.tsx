import Link from 'next/link';
import { Brand, DisclaimerBanner } from '@/components/Brand';

export const metadata = { title: 'Tentang demo — Nusa' };

const LIMITS = [
  ['Data rekening', 'Produk contoh dibuat otomatis saat pendaftaran. Nusa tidak membaca saldo atau mutasi.'],
  ['Transaksi', 'Tidak ada transfer, pembayaran, atau pembukaan rekening sungguhan.'],
  ['Nasihat keuangan', 'Nusa membandingkan fakta katalog, bukan merekomendasikan produk untuk Anda.'],
  ['Keluhan & status pengajuan', 'Di luar cakupan demo; diarahkan ke kanal layanan fiktif.'],
] as const;

export default function AboutPage() {
  return (
    <main className="mx-auto max-w-2xl px-5 py-10">
      <div className="flex items-center justify-between">
        <Brand />
        <Link
          href="/chat"
          className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-[12px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink"
        >
          Kembali ke Nusa
        </Link>
      </div>

      <h1 className="mt-8 text-2xl font-semibold tracking-tight">
        Tentang demo ini
      </h1>
      <p className="mt-2 text-sm leading-relaxed text-slate-600">
        Nusa adalah asisten produk untuk <strong>Bank Nusantara Mandiri</strong>,
        entitas fiktif. Aplikasi ini mendemonstrasikan RAG dengan sitasi: jawaban
        disusun hanya dari katalog yang ditulis khusus untuk demo, dan setiap
        klaim menunjuk bagian katalog yang mendasarinya.
      </p>

      <DisclaimerBanner className="mt-5" />

      <section className="mt-8">
        <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Batasan yang disengaja
        </h2>
        <dl className="mt-3 space-y-3">
          {LIMITS.map(([title, body]) => (
            <div
              key={title}
              className="rounded-xl border border-slate-200 bg-white p-3.5"
            >
              <dt className="text-[13px] font-medium text-ink">{title}</dt>
              <dd className="mt-0.5 text-[12.5px] leading-relaxed text-slate-600">
                {body}
              </dd>
            </div>
          ))}
        </dl>
      </section>

      <section className="mt-8 rounded-xl border border-slate-200 bg-white p-4">
        <h2 className="text-[13px] font-medium">Cara kerja singkat</h2>
        <ol className="mt-2 list-decimal space-y-1.5 pl-5 text-[12.5px] leading-relaxed text-slate-600">
          <li>Pertanyaan diperiksa aturan cakupan; di luar cakupan langsung ditolak.</li>
          <li>Pencarian hybrid memilih bagian katalog yang relevan.</li>
          <li>Model hanya boleh menjawab dari kutipan itu, dengan penanda [n].</li>
          <li>Penanda [n] dipetakan ke kartu sumber yang bisa Anda buka.</li>
        </ol>
      </section>

      <p className="mt-8 text-[11px] text-slate-400">
        Tidak ada afiliasi dengan bank nyata mana pun. Dibangun sebagai demo
        teknis.
      </p>
    </main>
  );
}
