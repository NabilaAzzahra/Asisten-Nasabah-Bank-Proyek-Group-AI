'use client';

import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';

type Props = {
  text: string;
  sourceCount: number;
  onCitation: (index: number) => void;
};

/**
 * Renders the answer and turns `[n]` into a clickable source chip.
 *
 * The rewrite emits a markdown link whose text is `[n]`, so react-markdown
 * parses it natively — no raw HTML, no rehype-raw, nothing injectable.
 */
export function Markdown({ text, sourceCount, onCitation }: Props) {
  const prepared = text.replace(/\[(\d+)\]/g, (match, digits: string) => {
    return `[${match}](#cite-${digits})`;
  });

  const components: Components = {
    a({ href, children }) {
      if (href?.startsWith('#cite-')) {
        const index = Number(href.slice('#cite-'.length));
        const valid = index >= 1 && index <= sourceCount;
        return (
          <button
            type="button"
            className="citation-chip"
            title={valid ? `Lihat sumber ${index}` : 'Sumber tidak ditemukan'}
            aria-label={`Lihat sumber ${index}`}
            onClick={() => valid && onCitation(index)}
            disabled={!valid}
          >
            {index}
          </button>
        );
      }
      return (
        <a href={href} target="_blank" rel="noopener noreferrer">
          {children}
        </a>
      );
    },
    table({ children }) {
      return (
        <div className="my-3 overflow-x-auto rounded-lg border border-slate-200">
          <table className="!my-0">{children}</table>
        </div>
      );
    },
  };

  return (
    <div className="answer text-[0.95rem]">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {prepared}
      </ReactMarkdown>
    </div>
  );
}
