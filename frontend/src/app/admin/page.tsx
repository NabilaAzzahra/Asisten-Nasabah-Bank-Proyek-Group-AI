'use client';

import { useEffect, useState, type FormEvent } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import DatePicker from 'react-date-picker';

import { api, ApiError, UnauthorizedError } from '@/lib/api';
import type {
  AdminProduct,
  AdminVersion,
  ContractError,
  Draft,
  GateQuestion,
  GateResult,
  Me,
  ProductInput,
  ProductStatus,
} from '@/lib/types';
import { Brand, DisclaimerBanner } from '@/components/Brand';
import { Spinner } from '@/components/Spinner';

const EMPTY_METADATA = {
  product: '',
  slug: '',
  code: '',
  category: 'tabungan',
  status: 'active' as ProductStatus,
  effective_date: '',
  currency: 'IDR',
  audience: 'individu',
  disclaimer: 'fiktif',
};

const CATEGORIES = [
  { value: 'tabungan', label: 'Tabungan', prefix: 'TAB' },
  { value: 'deposito', label: 'Deposito', prefix: 'DEP' },
  { value: 'kartu-kredit', label: 'Kartu Kredit', prefix: 'KK' },
  { value: 'kpr', label: 'KPR', prefix: 'KPR' },
  { value: 'kta', label: 'KTA', prefix: 'KTA' },
  { value: 'bancassurance', label: 'Bancassurance', prefix: 'ASR' },
  { value: 'layanan', label: 'Layanan', prefix: 'SDB' },
];

function nextCode(
  category: string,
  products: AdminProduct[],
  excludeId?: string,
) {
  const preset = CATEGORIES.find((item) => item.value === category);
  if (!preset) return null;
  const pattern = new RegExp(`^BNS-${preset.prefix}-(\\d+)$`, 'i');
  let highest = 0;
  for (const product of products) {
    if (product.id === excludeId) continue;
    const match = pattern.exec(product.code.trim());
    if (match) highest = Math.max(highest, Number(match[1]));
  }
  // shortcut: the next number comes from the loaded list; a concurrent Analyst
  // can pick the same one, so the unique index remains the real guard.
  return `BNS-${preset.prefix}-${String(highest + 1).padStart(3, '0')}`;
}

function formatDate(date: Date) {
  const month = String(date.getMonth() + 1).padStart(2, '0');
  const day = String(date.getDate()).padStart(2, '0');
  return `${date.getFullYear()}-${month}-${day}`;
}

function parseDate(value: string): Date | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value);
  if (!match) return null;
  return new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
}

type Metadata = typeof EMPTY_METADATA;
type Scope = 'list' | 'identity' | 'upload' | 'draft' | 'gate';
type Feedback = { scope: Scope; kind: 'ok' | 'error'; text: string };
type Compose = { mode: 'new' | 'existing' };
type Tab = 'product' | 'draft';

type Gate = {
  title: string;
  result: GateResult;
  contractErrors: ContractError[];
};

type PublishTarget = Pick<AdminVersion, 'id' | 'version'>;

type Ask = {
  title: string;
  body: string;
  confirmLabel: string;
  tone?: 'ink' | 'danger';
  resolve: (ok: boolean) => void;
};

function messageOf(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

export default function AdminPage() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [products, setProducts] = useState<AdminProduct[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>('product');
  const [compose, setCompose] = useState<Compose | null>(null);
  const [meta, setMeta] = useState<Metadata>(EMPTY_METADATA);
  const [file, setFile] = useState<File | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [markdown, setMarkdown] = useState('');
  const [gate, setGate] = useState<Gate | null>(null);
  const [editing, setEditing] = useState(false);
  const [edit, setEdit] = useState<ProductInput>({
    product: '',
    code: '',
    category: '',
    status: 'active',
  });
  const [busy, setBusy] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<Feedback | null>(null);
  const [pendingDelete, setPendingDelete] = useState<AdminProduct | null>(null);
  const [ask, setAsk] = useState<Ask | null>(null);

  const selected = products.find((product) => product.id === selectedId) ?? null;
  const dirty = Boolean(draft && markdown !== draft.markdown);
  const slugTaken =
    compose?.mode === 'new'
      ? products.find((product) => product.slug === meta.slug)
      : undefined;
  const newCodeTaken =
    compose?.mode === 'new'
      ? products.find(
          (product) =>
            product.code.toLowerCase() === meta.code.trim().toLowerCase(),
        )
      : undefined;
  const editCodeTaken = editing
    ? products.find(
        (product) =>
          product.id !== selected?.id &&
          product.code.toLowerCase() === edit.code.trim().toLowerCase(),
      )
    : undefined;

  useEffect(() => {
    let cancelled = false;
    api
      .me()
      .then((profile) => {
        if (cancelled) return;
        if (profile.user.role !== 'analyst') {
          router.replace('/chat');
          return;
        }
        setMe(profile);
        setBusy('load');
        api
          .adminProducts()
          .then((data) => {
            if (cancelled) return;
            setProducts(data.products);
            setSelectedId(data.products[0]?.id ?? null);
          })
          .catch((error) => {
            if (cancelled) return;
            setFeedback({
              scope: 'list',
              kind: 'error',
              text: messageOf(error, 'Gagal memuat produk.'),
            });
          })
          .finally(() => {
            if (!cancelled) setBusy(null);
          });
      })
      .catch(() => {
        if (!cancelled) router.replace('/login');
      });
    return () => {
      cancelled = true;
    };
  }, [router]);

  const showDraft = (next: Draft) => {
    setDraft(next);
    setMarkdown(next.markdown);
  };

  const fail = (scope: Scope, error: unknown, fallback: string) => {
    if (error instanceof UnauthorizedError) {
      router.replace('/login');
      return;
    }
    setFeedback({ scope, kind: 'error', text: messageOf(error, fallback) });
  };

  const feedbackFor = (scope: Scope) =>
    feedback?.scope === scope ? <FeedbackBanner feedback={feedback} /> : null;

  const refreshProducts = async () => {
    const data = await api.adminProducts();
    setProducts(data.products);
    return data.products;
  };

  // The action already succeeded; a failed reload is reported, not thrown away.
  const refreshOr = async (scope: Scope, ok: string, failed: string) => {
    try {
      await refreshProducts();
      setFeedback({ scope, kind: 'ok', text: ok });
    } catch (error) {
      if (error instanceof UnauthorizedError) {
        router.replace('/login');
        return;
      }
      setFeedback({ scope, kind: 'error', text: failed });
    }
  };

  const confirmAction = (options: Omit<Ask, 'resolve'>) =>
    new Promise<boolean>((resolve) => setAsk({ ...options, resolve }));

  const settleAsk = (ok: boolean) => {
    ask?.resolve(ok);
    setAsk(null);
  };

  const confirmDiscard = async () => {
    if (!dirty) return true;
    return confirmAction({
      title: 'Tinggalkan perubahan?',
      body: 'Draf yang sedang dibuka punya perubahan yang belum disimpan. Perubahan itu akan hilang.',
      confirmLabel: 'Tinggalkan',
      tone: 'danger',
    });
  };

  const selectProduct = async (id: string) => {
    if (id === selectedId || !(await confirmDiscard())) return;
    setSelectedId(id);
    setTab('product');
    setDraft(null);
    setMarkdown('');
    setGate(null);
    setEditing(false);
    setCompose(null);
    setFeedback(null);
  };

  const reload = async () => {
    if (busy) return;
    setBusy('load');
    setFeedback(null);
    try {
      await refreshProducts();
    } catch (error) {
      fail('list', error, 'Gagal memuat produk.');
    } finally {
      setBusy(null);
    }
  };

  const openVersion = async (version: AdminVersion) => {
    if (busy) return;
    if (draft?.id === version.id) {
      setTab('draft');
      return;
    }
    if (!(await confirmDiscard())) return;
    setBusy(`open:${version.id}`);
    setFeedback(null);
    try {
      showDraft(await api.version(version.id));
      setGate(null);
      setTab('draft');
    } catch (error) {
      setTab('draft');
      fail('gate', error, 'Gagal membuka versi.');
    } finally {
      setBusy(null);
    }
  };

  const startIdentity = () => {
    if (!selected) return;
    setEditing(true);
    setFeedback(null);
    setEdit({
      product: selected.product,
      code: selected.code,
      category: selected.category,
      status: selected.status,
    });
  };

  const saveIdentity = async (event: FormEvent) => {
    event.preventDefault();
    if (!selected || busy || editCodeTaken) return;
    setBusy('identity');
    setFeedback(null);
    try {
      await api.updateProduct(selected.id, edit);
      setEditing(false);
      await refreshOr(
        'identity',
        'Identitas produk diperbarui.',
        'Identitas tersimpan, tetapi daftar produk gagal dimuat. Tekan “Muat ulang”.',
      );
    } catch (error) {
      fail('identity', error, 'Gagal memperbarui produk.');
    } finally {
      setBusy(null);
    }
  };

  const removeProduct = async () => {
    if (!pendingDelete || busy) return;
    const product = pendingDelete;
    setBusy('delete');
    setFeedback(null);
    try {
      await api.deleteProduct(product.id);
      setPendingDelete(null);
      setSelectedId(null);
      setTab('product');
      setDraft(null);
      setMarkdown('');
      setGate(null);
      setEditing(false);
      setCompose(null);
      try {
        await refreshProducts();
      } catch (error) {
        if (error instanceof UnauthorizedError) {
          router.replace('/login');
          return;
        }
        setFeedback({
          scope: 'list',
          kind: 'error',
          text: `${product.product} dihapus, tetapi daftar produk gagal dimuat. Tekan “Muat ulang”.`,
        });
        return;
      }
      setFeedback({
        scope: 'list',
        kind: 'ok',
        text: `${product.product} dihapus dari katalog.`,
      });
    } catch (error) {
      setPendingDelete(null);
      fail('list', error, 'Gagal menghapus produk.');
    } finally {
      setBusy(null);
    }
  };

  const preview = async (product: AdminProduct, version: AdminVersion) => {
    if (busy) return;
    if (dirty && draft?.id === version.id) {
      setFeedback({
        scope: 'gate',
        kind: 'error',
        text: 'Simpan draf dulu sebelum menjalankan pratinjau.',
      });
      setTab('draft');
      return;
    }
    setBusy(`preview:${version.id}`);
    setFeedback(null);
    try {
      const result = await api.previewVersion(version.id);
      setGate({
        title: `${product.product} · versi ${version.version}`,
        result,
        contractErrors: result.contract_errors,
      });
      setFeedback({
        scope: 'gate',
        kind: result.ok ? 'ok' : 'error',
        text: result.ok
          ? 'Pratinjau lolos: retrieval menemukan semua chunk yang diharapkan.'
          : 'Pratinjau belum lolos gerbang publikasi.',
      });
    } catch (error) {
      fail('gate', error, 'Gagal mempratinjau versi.');
    } finally {
      setBusy(null);
      // The gate result renders in the Draft tab; switch once it is there.
      setTab('draft');
    }
  };

  const publish = async (product: AdminProduct, version: PublishTarget) => {
    if (busy) return;
    if (dirty && draft?.id === version.id) {
      setFeedback({
        scope: 'gate',
        kind: 'error',
        text: 'Simpan draf dulu sebelum mempublikasikan.',
      });
      setTab('draft');
      return;
    }
    if (draft && draft.id !== version.id && !(await confirmDiscard())) return;
    const confirmed = await confirmAction({
      title: `Publikasikan versi ${version.version}?`,
      body: `${product.product} akan memakai versi ini di chat. Publikasi memvalidasi kontrak, membuat embedding, menguji semua eval case, dan menjalankan smoke check, jadi perlu beberapa saat.`,
      confirmLabel: 'Publikasikan',
    });
    if (!confirmed) return;
    setBusy(`publish:${version.id}`);
    setFeedback(null);
    const title = `${product.product} · versi ${version.version}`;
    try {
      const published = await api.publishVersion(version.id);
      showDraft(published);
      setGate(
        published.gate
          ? {
              title,
              result: published.gate,
              contractErrors: published.contract_errors,
            }
          : null,
      );
      setTab('draft');
      await refreshOr(
        'gate',
        `Versi ${version.version} kini tayang di chat.`,
        `Versi ${version.version} kini tayang, tetapi daftar produk gagal dimuat. Tekan “Muat ulang”.`,
      );
    } catch (error) {
      const details =
        error instanceof ApiError
          ? (error.details as
              | { questions?: GateQuestion[]; contract_errors?: ContractError[] }
              | undefined)
          : undefined;
      // The gate panel lists every failing case, so it carries the failure alone.
      if (details?.questions || details?.contract_errors) {
        setGate({
          title,
          result: { ok: false, questions: details.questions ?? [] },
          contractErrors: details.contract_errors ?? [],
        });
      } else {
        fail('gate', error, 'Gagal memublikasikan versi.');
      }
      setTab('draft');
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    if (!draft || busy) return;
    setBusy('save');
    setFeedback(null);
    try {
      const next = await api.saveDraft(draft.id, markdown);
      showDraft(next);
      setGate(null);
      setFeedback({
        scope: 'draft',
        kind: next.contract_errors.length === 0 ? 'ok' : 'error',
        text:
          next.contract_errors.length === 0
            ? 'Draf valid dan siap dipublikasikan.'
            : 'Draf disimpan, tetapi masih ada pelanggaran.',
      });
    } catch (error) {
      fail('draft', error, 'Gagal menyimpan draf.');
    } finally {
      setBusy(null);
    }
  };

  const startCompose = (mode: Compose['mode']) => {
    if (mode === 'existing' && !selected) return;
    setCompose({ mode });
    setFile(null);
    setFeedback(null);
    setEditing(false);
    setMeta(
      mode === 'existing' && selected
        ? {
            ...EMPTY_METADATA,
            product: selected.product,
            slug: selected.slug,
            code: selected.code,
            category: selected.category,
            status: selected.status,
          }
        : {
            ...EMPTY_METADATA,
            code: nextCode(EMPTY_METADATA.category, products) ?? '',
          },
    );
  };

  const upload = async (event: FormEvent) => {
    event.preventDefault();
    if (!file || busy || slugTaken || newCodeTaken) return;
    if (!(await confirmDiscard())) return;
    setBusy('upload');
    setFeedback(null);
    try {
      const form = new FormData();
      form.set('file', file);
      const slug = meta.slug;
      for (const [key, value] of Object.entries(meta)) form.set(key, value);
      const next = await api.uploadDocument(form);
      setCompose(null);
      showDraft(next);
      setGate(null);
      setTab('draft');
      setFeedback({
        scope: 'draft',
        kind: 'ok',
        text: 'Draf dibuat. Periksa pelanggaran sebelum publikasi.',
      });
      try {
        const all = await refreshProducts();
        const match = all.find((product) => product.slug === slug);
        if (match) setSelectedId(match.id);
      } catch (error) {
        if (error instanceof UnauthorizedError) {
          router.replace('/login');
          return;
        }
        setFeedback({
          scope: 'list',
          kind: 'error',
          text: 'Draf dibuat, tetapi daftar produk gagal dimuat. Tekan “Muat ulang”.',
        });
      }
    } catch (error) {
      fail('upload', error, 'Gagal membuat draf dari PDF.');
    } finally {
      setBusy(null);
    }
  };

  if (!me) {
    return (
      <div className="grid min-h-screen place-items-center">
        <div className="flex flex-col items-center gap-3">
          <Brand />
          <p className="flex items-center gap-2 text-[12px] text-slate-500">
            <Spinner className="h-3.5 w-3.5" />
            Memeriksa akses analis…
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-6xl px-4 py-6">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Brand />
          <span className="rounded-full border border-brand-500/30 bg-brand-50 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-brand-600">
            Panel analis
          </span>
        </div>
        <Link
          href="/chat"
          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink"
        >
          ← Kembali ke chat
        </Link>
      </header>

      <div className="grid gap-4 lg:grid-cols-[290px_minmax(0,1fr)]">
        <aside className="space-y-3">
          <section className="rounded-xl border border-slate-200 bg-white p-3.5">
            <div className="mb-2 flex items-center justify-between gap-2">
              <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                Produk ({products.length})
              </h2>
              <button
                type="button"
                onClick={reload}
                disabled={busy !== null}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-0.5 text-[10.5px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
              >
                {busy === 'load' ? (
                  <>
                    <Spinner /> Memuat…
                  </>
                ) : (
                  'Muat ulang'
                )}
              </button>
            </div>

            <button
              type="button"
              onClick={() => startCompose('new')}
              disabled={busy !== null}
              className="mb-2 w-full rounded-lg bg-ink px-2.5 py-1.5 text-[11.5px] font-semibold text-white hover:opacity-90 disabled:opacity-50"
            >
              + Produk baru
            </button>

            {feedbackFor('list')}

            {products.length === 0 ? (
              <p className="flex items-center gap-2 text-[11.5px] text-slate-500">
                {busy === 'load' && <Spinner />}
                {busy === 'load' ? 'Memuat produk…' : 'Belum ada produk.'}
              </p>
            ) : (
              <ul className="max-h-64 space-y-1 overflow-y-auto pr-0.5 lg:max-h-[calc(100vh-15rem)]">
                {products.map((product) => {
                  const active = product.id === selectedId;
                  const drafts = product.versions.filter(
                    (version) => version.status === 'draft',
                  ).length;
                  return (
                    <li key={product.id}>
                      <button
                        type="button"
                        onClick={() => selectProduct(product.id)}
                        aria-current={active ? 'true' : undefined}
                        disabled={busy !== null}
                        className={`w-full rounded-lg border px-2.5 py-2 text-left transition-colors disabled:opacity-70 ${
                          active
                            ? 'border-brand-100 bg-brand-50'
                            : 'border-transparent hover:border-slate-200 hover:bg-paper'
                        }`}
                      >
                        <span className="flex items-center gap-1.5">
                          <span className="truncate text-[12px] font-semibold text-ink">
                            {product.product}
                          </span>
                          <ProductBadges product={product} />
                        </span>
                        <span className="mt-0.5 block truncate text-[10.5px] text-slate-500">
                          {product.slug} · {product.versions.length} versi
                          {drafts > 0 && ` · ${drafts} draf`}
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </section>
        </aside>

        <div className="min-w-0 space-y-4">
          {compose ? (
            <section className="rounded-xl border border-slate-200 bg-white p-3.5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  {compose.mode === 'new'
                    ? 'Produk baru'
                    : `Unggah versi baru${selected ? ` · ${selected.product}` : ''}`}
                </h2>
                <button
                  type="button"
                  onClick={() => {
                    setCompose(null);
                    setFile(null);
                    setFeedback(null);
                  }}
                  disabled={busy !== null}
                  className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                >
                  Batal
                </button>
              </div>

              <form onSubmit={upload} className="space-y-3">
                {feedbackFor('upload')}

                <div className="grid gap-2 sm:grid-cols-3">
                  <Text
                    label="Produk"
                    value={meta.product}
                    onChange={(product) => setMeta({ ...meta, product })}
                    placeholder="Tabungan Nusantara"
                    readOnly={compose.mode === 'existing'}
                    required
                  />
                  <Text
                    label="Slug"
                    value={meta.slug}
                    onChange={(slug) => setMeta({ ...meta, slug })}
                    placeholder="tabungan-nusantara"
                    readOnly={compose.mode === 'existing'}
                    required
                  />
                  <Text
                    label="Kode"
                    value={meta.code}
                    onChange={(code) => setMeta({ ...meta, code })}
                    placeholder="BNS-TAB-001"
                    readOnly={compose.mode === 'existing'}
                    required
                  />
                </div>

                {newCodeTaken && (
                  <Notice>
                    Kode “{meta.code}” sudah dipakai {newCodeTaken.product}.
                    Pilih kode lain.
                  </Notice>
                )}

                <div className="grid gap-2 sm:grid-cols-3">
                  <Category
                    value={meta.category}
                    onChange={(category) =>
                      setMeta({
                        ...meta,
                        category,
                        code: nextCode(category, products) ?? meta.code,
                      })
                    }
                    disabled={compose.mode === 'existing'}
                  />
                  <Status
                    value={meta.status}
                    onChange={(status) => setMeta({ ...meta, status })}
                    disabled={compose.mode === 'existing'}
                  />
                  <EffectiveDate
                    value={meta.effective_date}
                    onChange={(effective_date) =>
                      setMeta({ ...meta, effective_date })
                    }
                  />
                </div>

                <div className="grid gap-2 sm:grid-cols-2">
                  <Text
                    label="Mata uang"
                    value={meta.currency}
                    onChange={(currency) => setMeta({ ...meta, currency })}
                  />
                  <Text
                    label="Segmen"
                    value={meta.audience}
                    onChange={(audience) => setMeta({ ...meta, audience })}
                  />
                </div>

                {compose.mode === 'existing' && (
                  <p className="text-[10.5px] text-slate-500">
                    Identitas produk yang sudah ada terkunci. Ubah lewat “Ubah
                    identitas” pada tab Produk.
                  </p>
                )}

                {slugTaken && (
                  <Notice>
                    Slug “{meta.slug}” sudah dipakai {slugTaken.product}. Buka
                    produk itu dan pilih “Unggah versi baru”.
                  </Notice>
                )}

                <label className="block">
                  <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-400">
                    Berkas PDF
                  </span>
                  <input
                    type="file"
                    accept="application/pdf,.pdf"
                    onChange={(event) =>
                      setFile(event.target.files?.[0] ?? null)
                    }
                    className="block w-full text-[11px] text-slate-600 file:mr-2 file:rounded-md file:border-0 file:bg-slate-100 file:px-2.5 file:py-1.5 file:text-[11px] file:font-medium hover:file:bg-slate-200"
                    required
                  />
                </label>

                <button
                  type="submit"
                  disabled={
                    busy !== null ||
                    !file ||
                    Boolean(slugTaken) ||
                    Boolean(newCodeTaken)
                  }
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-ink px-3 py-2 text-[12px] font-semibold text-white transition-opacity hover:opacity-90 disabled:opacity-50"
                >
                  {busy === 'upload' ? (
                    <>
                      <Spinner /> Memproses…
                    </>
                  ) : (
                    'Unggah dan buat draf'
                  )}
                </button>
              </form>
            </section>
          ) : !selected ? (
            <section className="grid min-h-[18rem] place-items-center rounded-xl border border-dashed border-slate-300 bg-white/60 p-6 text-center">
              <p className="max-w-sm text-[12px] leading-relaxed text-slate-500">
                Pilih produk di kiri, atau buat produk baru untuk mengunggah
                PDF.
              </p>
            </section>
          ) : (
            <>
              <section className="rounded-xl border border-slate-200 bg-white p-3.5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <h1 className="truncate text-base font-semibold tracking-tight text-ink">
                        {selected.product}
                      </h1>
                      <ProductBadges product={selected} />
                    </div>
                    <p className="mt-0.5 truncate text-[11px] text-slate-500">
                      {selected.slug} · {selected.code} · {selected.category}
                    </p>
                  </div>
                  <div
                    role="tablist"
                    aria-label="Bagian produk"
                    className="flex shrink-0 gap-1 rounded-lg bg-slate-100 p-1"
                  >
                    <TabButton
                      id="tab-product"
                      controls="panel-product"
                      active={tab === 'product'}
                      onClick={() => setTab('product')}
                    >
                      Produk
                    </TabButton>
                    <TabButton
                      id="tab-draft"
                      controls="panel-draft"
                      active={tab === 'draft'}
                      disabled={!draft && !gate}
                      onClick={() => setTab('draft')}
                    >
                      Draf
                    </TabButton>
                  </div>
                </div>
              </section>

              {tab === 'product' ? (
                <div
                  role="tabpanel"
                  id="panel-product"
                  aria-labelledby="tab-product"
                  className="space-y-4"
                >
                  <section className="rounded-xl border border-slate-200 bg-white p-3.5">
                    <div className="mb-3 flex items-center justify-between gap-2">
                      <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Identitas produk
                      </h2>
                      {!editing && (
                        <button
                          type="button"
                          onClick={startIdentity}
                          disabled={busy !== null}
                          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                        >
                          Ubah identitas
                        </button>
                      )}
                    </div>

                    {feedbackFor('identity')}

                    {editing ? (
                      <form onSubmit={saveIdentity} className="space-y-2">
                        <div className="grid gap-2 sm:grid-cols-3">
                          <Text
                            label="Produk"
                            value={edit.product}
                            onChange={(product) =>
                              setEdit({ ...edit, product })
                            }
                            required
                          />
                          <Text
                            label="Kode"
                            value={edit.code}
                            onChange={(code) => setEdit({ ...edit, code })}
                            required
                          />
                          <Category
                            value={edit.category}
                            onChange={(category) =>
                              setEdit({
                                ...edit,
                                category,
                                code:
                                  nextCode(category, products, selected.id) ??
                                  edit.code,
                              })
                            }
                          />
                        </div>

                        {editCodeTaken && (
                          <Notice>
                            Kode “{edit.code}” sudah dipakai{' '}
                            {editCodeTaken.product}. Pilih kode lain.
                          </Notice>
                        )}

                        <Status
                          value={edit.status}
                          onChange={(status) => setEdit({ ...edit, status })}
                        />
                        <div className="flex gap-2">
                          <button
                            type="submit"
                            disabled={busy !== null || Boolean(editCodeTaken)}
                            className="rounded-lg bg-ink px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-50"
                          >
                            {busy === 'identity'
                              ? 'Menyimpan…'
                              : 'Simpan identitas'}
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditing(false)}
                            disabled={busy !== null}
                            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                          >
                            Batal
                          </button>
                        </div>
                      </form>
                    ) : (
                      <dl className="grid gap-3 sm:grid-cols-3">
                        <Field label="Nama" value={selected.product} />
                        <Field label="Kode" value={selected.code} />
                        <Field label="Kategori" value={selected.category} />
                        <Field label="Slug" value={selected.slug} />
                        <Field
                          label="Status"
                          value={
                            selected.status === 'active'
                              ? 'Aktif'
                              : 'Dihentikan'
                          }
                        />
                        <Field
                          label="Versi"
                          value={`${selected.versions.length}`}
                        />
                      </dl>
                    )}
                  </section>

                  <section className="rounded-xl border border-slate-200 bg-white p-3.5">
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                        Versi ({selected.versions.length})
                      </h2>
                      <button
                        type="button"
                        onClick={() => startCompose('existing')}
                        disabled={busy !== null}
                        className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                      >
                        Unggah versi baru
                      </button>
                    </div>

                    {selected.versions.length === 0 ? (
                      <p className="text-[11.5px] text-slate-500">
                        Belum ada versi.
                      </p>
                    ) : (
                      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-100">
                        {selected.versions.map((version) => (
                          <li
                            key={version.id}
                            className="flex flex-wrap items-center gap-2 px-2.5 py-2"
                          >
                            <span className="text-[11.5px] font-medium text-slate-700">
                              Versi {version.version}
                            </span>
                            <Badge label={version.status} />
                            <div className="ml-auto flex flex-wrap gap-1.5">
                              <button
                                type="button"
                                onClick={() => openVersion(version)}
                                disabled={busy !== null}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-0.5 text-[10.5px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                              >
                                {busy === `open:${version.id}` ? (
                                  <>
                                    <Spinner /> Membuka…
                                  </>
                                ) : (
                                  'Buka'
                                )}
                              </button>
                              <button
                                type="button"
                                onClick={() => preview(selected, version)}
                                disabled={busy !== null}
                                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-0.5 text-[10.5px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                              >
                                {busy === `preview:${version.id}` ? (
                                  <>
                                    <Spinner /> Mempratinjau…
                                  </>
                                ) : (
                                  'Pratinjau'
                                )}
                              </button>
                              {(version.status === 'draft' ||
                                version.status === 'archived') && (
                                <button
                                  type="button"
                                  onClick={() => publish(selected, version)}
                                  disabled={busy !== null}
                                  className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-2 py-0.5 text-[10.5px] font-semibold text-white hover:opacity-90 disabled:opacity-50"
                                >
                                  {busy === `publish:${version.id}` ? (
                                    <>
                                      <Spinner /> Memublikasikan…
                                    </>
                                  ) : version.status === 'archived' ? (
                                    'Publikasikan ulang'
                                  ) : (
                                    'Publikasikan'
                                  )}
                                </button>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    )}
                  </section>

                  <section className="rounded-xl border border-rose-200 bg-rose-50/50 p-3.5">
                    <h2 className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-rose-700">
                      Hapus produk
                    </h2>
                    <p
                      id="delete-product-hint"
                      className="text-[11.5px] leading-relaxed text-slate-600"
                    >
                      Produk ini hilang dari katalog dan dari jawaban chat,
                      bersama seluruh versi dan chunk-nya. Slug{' '}
                      <span className="font-mono">{selected.slug}</span> tidak
                      bisa dipakai lagi.
                    </p>
                    <button
                      type="button"
                      onClick={() => setPendingDelete(selected)}
                      disabled={busy !== null}
                      aria-describedby="delete-product-hint"
                      className="mt-2.5 flex min-h-[44px] items-center gap-1.5 rounded-lg border border-rose-300 bg-white px-3 py-2 text-[11.5px] font-semibold text-rose-600 transition-colors hover:border-rose-400 hover:bg-rose-100 disabled:opacity-50"
                    >
                      <TrashIcon />
                      Hapus produk
                    </button>
                  </section>
                </div>
              ) : (
                <div
                  role="tabpanel"
                  id="panel-draft"
                  aria-labelledby="tab-draft"
                  className="space-y-4"
                >
                  {feedbackFor('gate')}
                  {gate && (
                    <GatePanel
                      title={gate.title}
                      result={gate.result}
                      contractErrors={gate.contractErrors}
                    />
                  )}

                  {draft ? (
                    <>
                      <section className="rounded-xl border border-slate-200 bg-white p-3.5">
                        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                          <h2 className="flex items-center gap-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                            Draf versi {draft.version}
                            <Badge label={draft.status} />
                          </h2>
                          <div className="flex flex-wrap items-center gap-2">
                            {draft.status === 'draft' && (
                              <button
                                type="button"
                                onClick={() => publish(selected, draft)}
                                disabled={busy !== null}
                                className="inline-flex items-center gap-1.5 rounded-lg bg-ink px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90 disabled:opacity-50"
                              >
                                {busy === `publish:${draft.id}` ? (
                                  <>
                                    <Spinner /> Memublikasikan…
                                  </>
                                ) : (
                                  'Publikasikan draf'
                                )}
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={save}
                              disabled={busy !== null || draft.status !== 'draft'}
                              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
                            >
                              {draft.status !== 'draft' ? (
                                'Terkunci'
                              ) : busy === 'save' ? (
                                <>
                                  <Spinner /> Menyimpan…
                                </>
                              ) : (
                                'Simpan & validasi'
                              )}
                            </button>
                          </div>
                        </div>
                        {feedbackFor('draft')}
                        <textarea
                          value={markdown}
                          onChange={(event) => {
                            setMarkdown(event.target.value);
                            if (gate) setGate(null);
                          }}
                          readOnly={draft.status !== 'draft'}
                          spellCheck={false}
                          rows={22}
                          className="mt-2 w-full resize-y rounded-lg border border-slate-200 bg-paper px-3 py-2 font-mono text-[12px] leading-relaxed text-ink read-only:opacity-70"
                        />
                      </section>

                      <div className="grid gap-4 md:grid-cols-2">
                        <section className="rounded-xl border border-slate-200 bg-white p-3.5">
                          <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                            Pelanggaran ({draft.contract_errors.length})
                          </h2>
                          {draft.contract_errors.length === 0 ? (
                            <p className="text-[12px] text-emerald-700">
                              Tidak ada pelanggaran. Draf lolos validasi
                              kontrak.
                            </p>
                          ) : (
                            <ul className="space-y-2">
                              {draft.contract_errors.map((error, index) => (
                                <li
                                  key={`${error.code}-${index}`}
                                  className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-2 text-[11.5px] text-rose-800"
                                >
                                  <p>{error.message}</p>
                                  {error.numbers &&
                                    error.numbers.length > 0 && (
                                      <p className="mt-1 font-mono text-[10.5px]">
                                        Angka: {error.numbers.join(', ')}
                                      </p>
                                    )}
                                </li>
                              ))}
                            </ul>
                          )}
                        </section>

                        <section className="rounded-xl border border-slate-200 bg-white p-3.5">
                          <h2 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                            Pratinjau chunk ({draft.chunks.length})
                          </h2>
                          <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                            {draft.chunks.map((chunk) => (
                              <article
                                key={chunk.id}
                                className="rounded-lg border border-slate-100 bg-paper px-2.5 py-2"
                              >
                                <h3 className="text-[11px] font-semibold text-slate-700">
                                  {chunk.section}
                                </h3>
                                <p className="mt-1 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-600">
                                  {chunk.text}
                                </p>
                              </article>
                            ))}
                          </div>
                        </section>
                      </div>
                    </>
                  ) : (
                    <section className="grid min-h-[14rem] place-items-center rounded-xl border border-dashed border-slate-300 bg-white/60 p-6 text-center">
                      <p className="max-w-sm text-[12px] leading-relaxed text-slate-500">
                        Pilih versi dan tekan “Buka” untuk menyunting draf.
                      </p>
                    </section>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>

      <DisclaimerBanner className="mt-5" />

      {pendingDelete && (
        <DeleteProductDialog
          product={pendingDelete}
          busy={busy === 'delete'}
          onCancel={() => busy === null && setPendingDelete(null)}
          onConfirm={removeProduct}
        />
      )}

      {ask && (
        <ConfirmDialog
          title={ask.title}
          body={ask.body}
          confirmLabel={ask.confirmLabel}
          tone={ask.tone}
          onCancel={() => settleAsk(false)}
          onConfirm={() => settleAsk(true)}
        />
      )}
    </div>
  );
}

function Notice({ children }: { children: React.ReactNode }) {
  return (
    <p className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-[11px] text-amber-900">
      {children}
    </p>
  );
}

function FeedbackBanner({ feedback }: { feedback: Feedback }) {
  const error = feedback.kind === 'error';
  return (
    <p
      role={error ? 'alert' : 'status'}
      className={`mb-2 rounded-lg border px-2.5 py-2 text-[11.5px] ${
        error
          ? 'border-rose-200 bg-rose-50 text-rose-800'
          : 'border-emerald-200 bg-emerald-50 text-emerald-800'
      }`}
    >
      {feedback.text}
    </p>
  );
}

function TabButton({
  id,
  controls,
  active,
  disabled = false,
  onClick,
  children,
}: {
  id: string;
  controls: string;
  active: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      role="tab"
      id={id}
      aria-controls={controls}
      aria-selected={active}
      disabled={disabled}
      onClick={onClick}
      className={`rounded-md px-2.5 py-1 text-[11px] font-medium transition-colors disabled:opacity-40 ${
        active ? 'bg-white text-ink shadow-sm' : 'text-slate-500 hover:text-ink'
      }`}
    >
      {children}
    </button>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
        {label}
      </dt>
      <dd className="mt-0.5 text-[12px] text-slate-700">{value}</dd>
    </div>
  );
}

function ProductBadges({ product }: { product: AdminProduct }) {
  const served = product.versions.some(
    (version) => version.status === 'published',
  );
  return (
    <>
      {product.status === 'discontinued' && <Badge label="discontinued" />}
      {served ? (
        <Badge label="published" />
      ) : product.versions.length > 0 ? (
        <Badge label="draft" />
      ) : null}
    </>
  );
}

function Badge({ label }: { label: string }) {
  const tones: Record<string, string> = {
    active: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    published: 'border-emerald-200 bg-emerald-50 text-emerald-700',
    draft: 'border-amber-200 bg-amber-50 text-amber-700',
    archived: 'border-amber-200 bg-amber-50 text-amber-700',
    discontinued: 'border-rose-200 bg-rose-50 text-rose-700',
  };
  const labels: Record<string, string> = {
    active: 'Aktif',
    published: 'Terbit',
    draft: 'Draf',
    archived: 'Arsip',
    discontinued: 'Dihentikan',
  };
  return (
    <span
      className={`rounded-full border px-1.5 py-0.5 text-[9.5px] font-semibold uppercase tracking-wider ${
        tones[label] ?? 'border-slate-200 bg-slate-50 text-slate-600'
      }`}
    >
      {labels[label] ?? label}
    </span>
  );
}

function TrashIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 20 20"
      fill="currentColor"
      className="h-3.5 w-3.5"
    >
      <path
        fillRule="evenodd"
        d="M8.75 1.5a1.5 1.5 0 0 0-1.5 1.5v.5H4.5a.75.75 0 0 0 0 1.5h.44l.72 10.1A2.25 2.25 0 0 0 7.9 17.25h4.2a2.25 2.25 0 0 0 2.24-2.15l.72-10.1h.44a.75.75 0 0 0 0-1.5h-2.75v-.5a1.5 1.5 0 0 0-1.5-1.5h-2.5Zm.5 2v-.5h1.5v.5h-1.5ZM8 7a.75.75 0 0 1 .75.75v5.5a.75.75 0 0 1-1.5 0v-5.5A.75.75 0 0 1 8 7Zm4 0a.75.75 0 0 1 .75.75v5.5a.75.75 0 0 1-1.5 0v-5.5A.75.75 0 0 1 12 7Z"
        clipRule="evenodd"
      />
    </svg>
  );
}

function ConfirmDialog({
  title,
  body,
  confirmLabel,
  tone = 'ink',
  onCancel,
  onConfirm,
}: {
  title: string;
  body: string;
  confirmLabel: string;
  tone?: 'ink' | 'danger';
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4"
      role="presentation"
      onKeyDown={(event) => {
        if (event.key === 'Escape') onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="confirm-dialog-title"
        aria-describedby="confirm-dialog-body"
        className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-4 shadow-xl"
      >
        <h2 id="confirm-dialog-title" className="text-sm font-semibold text-ink">
          {title}
        </h2>
        <p
          id="confirm-dialog-body"
          className="mt-2 text-[12px] leading-relaxed text-slate-600"
        >
          {body}
        </p>
        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            autoFocus
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink"
          >
            Batal
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold text-white disabled:opacity-50 ${
              tone === 'danger'
                ? 'bg-rose-600 hover:bg-rose-700'
                : 'bg-ink hover:bg-brand-600'
            }`}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>
  );
}

function DeleteProductDialog({
  product,
  busy,
  onCancel,
  onConfirm,
}: {
  product: AdminProduct;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  return (
    <div
      className="fixed inset-0 z-50 grid place-items-center bg-slate-900/40 p-4"
      role="presentation"
      onKeyDown={(event) => {
        if (event.key === 'Escape' && !busy) onCancel();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="delete-product-title"
        aria-describedby="delete-product-body"
        className="w-full max-w-sm rounded-xl border border-slate-200 bg-white p-4 shadow-xl"
      >
        <h2
          id="delete-product-title"
          className="text-sm font-semibold text-ink"
        >
          Hapus produk?
        </h2>
        <div
          id="delete-product-body"
          className="mt-2 space-y-2 text-[12px] text-slate-600"
        >
          <p>
            <span className="font-semibold text-ink">{product.product}</span> (
            {product.slug}) akan dihapus permanen bersama{' '}
            {product.versions.length} versi, seluruh chunk, eval case, dan
            riwayat publikasinya.
          </p>
          <p className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-2 text-amber-800">
            Katalog tidak lagi menampilkan produk ini dan jawaban chat untuk
            produk ini berhenti. Tindakan ini tidak bisa dibatalkan.
          </p>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button
            type="button"
            onClick={onCancel}
            disabled={busy}
            autoFocus
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 hover:border-slate-300 hover:text-ink disabled:opacity-50"
          >
            Batal
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className="rounded-lg bg-rose-600 px-2.5 py-1 text-[11px] font-semibold text-white hover:bg-rose-700 disabled:opacity-50"
          >
            {busy ? 'Menghapus…' : 'Hapus'}
          </button>
        </div>
      </div>
    </div>
  );
}

function GatePanel({
  title,
  result,
  contractErrors,
}: {
  title: string;
  result: GateResult;
  contractErrors: ContractError[];
}) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3.5">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Hasil gerbang · {title}
        </h2>
        <span
          className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider ${
            result.ok
              ? 'border-emerald-200 bg-emerald-50 text-emerald-700'
              : 'border-rose-200 bg-rose-50 text-rose-700'
          }`}
        >
          {result.ok ? 'Lolos' : 'Belum lolos'}
        </span>
      </div>
      {contractErrors.length > 0 && (
        <ul className="mb-2 space-y-1.5">
          {contractErrors.map((error, index) => (
            <li
              key={`${error.code}-${index}`}
              className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-2 text-[11.5px] text-rose-800"
            >
              {error.message}
            </li>
          ))}
        </ul>
      )}
      {result.questions.length === 0 ? (
        <p className="text-[12px] text-slate-500">
          {contractErrors.length > 0
            ? 'Retrieval dilewati karena draf masih melanggar kontrak.'
            : 'Tidak ada pertanyaan eval.'}
        </p>
      ) : (
        <ul className="space-y-2">
          {result.questions.map((item, index) => (
            <li
              key={`${item.question}-${index}`}
              className={`rounded-lg border px-2.5 py-2 text-[11.5px] ${
                item.passed
                  ? 'border-emerald-100 bg-emerald-50/60 text-emerald-900'
                  : 'border-rose-200 bg-rose-50 text-rose-900'
              }`}
            >
              <p className="font-medium">
                {item.passed ? 'Lolos' : 'Gagal'} · {item.question}
              </p>
              <p className="mt-0.5 text-[10.5px] opacity-80">
                Harapan: {item.expected_section} · {item.expected_slug}
                {item.reason ? ` · ${item.reason}` : ''}
              </p>
              {item.top_hits.length > 0 && (
                <p className="mt-0.5 font-mono text-[10px] opacity-70">
                  Teratas:{' '}
                  {item.top_hits
                    .map((hit) => `${hit.slug ?? '?'} / ${hit.section ?? '?'}`)
                    .join(' · ')}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function Category({
  value,
  onChange,
  disabled = false,
}: {
  value: string;
  onChange: (value: string) => void;
  disabled?: boolean;
}) {
  const known = CATEGORIES.some((category) => category.value === value);
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-400">
        Kategori
      </span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        required
        className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[12px] disabled:bg-slate-50 disabled:text-slate-500"
      >
        {!known && <option value={value}>{value}</option>}
        {CATEGORIES.map((category) => (
          <option key={category.value} value={category.value}>
            {category.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function EffectiveDate({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-400">
        Tanggal efektif
      </span>
      <DatePicker
        locale="id-ID"
        format="y-MM-dd"
        value={parseDate(value)}
        onChange={(next) =>
          onChange(Array.isArray(next) ? '' : next ? formatDate(next) : '')
        }
        clearIcon={value ? '×' : null}
        clearAriaLabel="Kosongkan tanggal"
        calendarAriaLabel="Buka kalender"
        dayAriaLabel="Hari"
        monthAriaLabel="Bulan"
        yearAriaLabel="Tahun"
        className="w-full"
      />
    </label>
  );
}

function Status({
  value,
  onChange,
  disabled = false,
}: {
  value: ProductStatus;
  onChange: (value: ProductStatus) => void;
  disabled?: boolean;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-400">
        Status
      </span>
      <select
        value={value}
        onChange={(event) => onChange(event.target.value as ProductStatus)}
        disabled={disabled}
        className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[12px] disabled:bg-slate-50 disabled:text-slate-500"
      >
        <option value="active">Aktif</option>
        <option value="discontinued">Dihentikan</option>
      </select>
    </label>
  );
}

function Text({
  label,
  value,
  onChange,
  placeholder,
  readOnly = false,
  required = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  readOnly?: boolean;
  required?: boolean;
}) {
  return (
    <label className="block">
      <span className="mb-1 block text-[10px] font-medium uppercase tracking-wider text-slate-400">
        {label}
      </span>
      <input
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        readOnly={readOnly}
        required={required}
        className="w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-[12px] read-only:bg-slate-50 read-only:text-slate-500"
      />
    </label>
  );
}
