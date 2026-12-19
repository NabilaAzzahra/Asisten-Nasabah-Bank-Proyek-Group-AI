import type { HeldProduct } from '@/lib/types';
import { clsx } from '@/lib/clsx';

type Props = {
  products: HeldProduct[];
  activeSlug?: string | null;
  onAsk: (question: string) => void;
  disabled?: boolean;
};

/**
 * Starter questions, grouped per held product. Three or four each, kept short
 * enough to read in a narrow sidebar.
 */
export function StarterQuestions({ products, activeSlug, onAsk, disabled }: Props) {
  return (
    <div className="space-y-4">
      {products.map((product) => (
        <section
          key={product.slug}
          className={clsx(
            'rounded-xl border p-3 transition-colors',
            activeSlug === product.slug
              ? 'border-brand-100 bg-brand-50/60'
              : 'border-slate-200 bg-white',
          )}
        >
          <header className="mb-2 flex items-baseline justify-between gap-2">
            <h3 className="text-[12px] font-semibold leading-snug text-ink">
              {product.product}
            </h3>
            <span className="shrink-0 text-[10px] tabular-nums text-slate-400">
              {product.account_masked}
            </span>
          </header>
          <ul className="space-y-1">
            {product.starter_questions.map((question) => (
              <li key={question}>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onAsk(question)}
                  className="group flex w-full gap-1.5 rounded-md px-1.5 py-1 text-left text-[11.5px] leading-snug text-slate-600 transition-colors hover:bg-white hover:text-brand-600 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  <span
                    aria-hidden
                    className="mt-0.5 text-slate-300 transition-colors group-hover:text-brand-500"
                  >
                    ›
                  </span>
                  <span>{question}</span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}
