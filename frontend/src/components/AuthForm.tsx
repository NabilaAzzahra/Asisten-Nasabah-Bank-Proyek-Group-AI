'use client';

import { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';

import { api, ApiError } from '@/lib/api';
import { Brand, DisclaimerBanner } from './Brand';

type Mode = 'login' | 'signup';

export function AuthForm({ mode }: { mode: Mode }) {
  const router = useRouter();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const isSignup = mode === 'signup';

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(null);
    setBusy(true);
    try {
      if (isSignup) {
        await api.signup(name, email, password);
      } else {
        await api.login(email, password);
      }
      router.replace('/chat');
      router.refresh();
    } catch (exception) {
      setError(
        exception instanceof ApiError
          ? exception.message
          : 'Tidak dapat terhubung ke server. Coba lagi.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      <section className="hidden flex-col justify-between bg-ink px-10 py-10 text-white lg:flex">
        <Brand />
        <div className="max-w-md">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-white/50">
            Demo internal
          </p>
          <h1 className="mt-3 text-4xl font-semibold leading-[1.15] tracking-tight">
            Jawaban produk yang bisa Anda telusuri sampai ke sumbernya.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-white/70">
            Nusa menjawab pertanyaan tentang produk Bank Nusantara Mandiri hanya
            dari katalog internal. Setiap klaim membawa sitasi ke bagian katalog
            yang dipakai.
          </p>
          <ul className="mt-8 space-y-3 text-[13px] text-white/70">
            <li className="flex gap-2.5">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-white/40" />
              Sitasi inline ke kutipan katalog, bukan ringkasan tanpa jejak.
            </li>
            <li className="flex gap-2.5">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-white/40" />
              Menolak pertanyaan saldo, transaksi, dan nasihat keuangan pribadi.
            </li>
            <li className="flex gap-2.5">
              <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-white/40" />
              Data rekening pada demo dibuat otomatis dan tidak nyata.
            </li>
          </ul>
        </div>
        <p className="text-[11px] text-white/40">
          Bank Nusantara Mandiri adalah entitas fiktif.
        </p>
      </section>

      <section className="flex items-center justify-center px-5 py-10">
        <div className="w-full max-w-sm">
          <div className="mb-6 lg:hidden">
            <Brand />
          </div>

          <h2 className="text-2xl font-semibold tracking-tight">
            {isSignup ? 'Buat akun demo' : 'Masuk ke Nusa'}
          </h2>
          <p className="mt-1.5 text-[13px] leading-relaxed text-slate-500">
            {isSignup
              ? 'Akun ini hanya untuk demo. Kami menambahkan tiga produk contoh ke profil Anda secara otomatis.'
              : 'Gunakan email dan kata sandi yang Anda daftarkan pada demo ini.'}
          </p>

          <form onSubmit={submit} className="mt-6 space-y-3.5">
            {isSignup && (
              <Field
                label="Nama lengkap"
                value={name}
                onChange={setName}
                autoComplete="name"
                placeholder="Nama sesuai identitas"
                required
              />
            )}
            <Field
              label="Email"
              type="email"
              value={email}
              onChange={setEmail}
              autoComplete="email"
              placeholder="nama@email.com"
              required
            />
            <Field
              label="Kata sandi"
              type="password"
              value={password}
              onChange={setPassword}
              autoComplete={isSignup ? 'new-password' : 'current-password'}
              placeholder={isSignup ? 'Minimal 8 karakter, huruf dan angka' : 'Kata sandi'}
              required
            />

            {error && (
              <p
                role="alert"
                className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-[12px] text-rose-800"
              >
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={busy}
              className="mt-1 w-full rounded-xl bg-ink px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-brand-600 disabled:cursor-wait disabled:opacity-70"
            >
              {busy
                ? 'Memproses…'
                : isSignup
                  ? 'Buat akun demo'
                  : 'Masuk'}
            </button>
          </form>

          <p className="mt-4 text-center text-[12.5px] text-slate-500">
            {isSignup ? 'Sudah punya akun?' : 'Belum punya akun demo?'}{' '}
            <Link
              href={isSignup ? '/login' : '/signup'}
              className="font-medium text-brand-600 hover:underline"
            >
              {isSignup ? 'Masuk' : 'Daftar'}
            </Link>
          </p>

          <DisclaimerBanner className="mt-6" />
        </div>
      </section>
    </main>
  );
}

function Field({
  label,
  value,
  onChange,
  type = 'text',
  placeholder,
  autoComplete,
  required,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  type?: string;
  placeholder?: string;
  autoComplete?: string;
  required?: boolean;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-[12px] font-medium text-slate-600">
        {label}
      </span>
      <input
        type={type}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        autoComplete={autoComplete}
        required={required}
        className="w-full rounded-xl border border-slate-200 bg-white px-3 py-2.5 text-sm outline-none transition-colors placeholder:text-slate-400 focus:border-brand-500/50 focus:ring-2 focus:ring-brand-500/10"
      />
    </label>
  );
}
