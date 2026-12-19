export type Source = {
  index: number;
  id: string;
  product: string;
  section: string;
  status?: string | null;
  effective_date?: string | null;
  text: string;
};

export type HeldProduct = {
  slug: string;
  product: string;
  code: string;
  category: string;
  status: string;
  catalog_status: string;
  account_masked: string;
  opened_at: string;
  starter_questions: string[];
};

export type Me = {
  user: { name: string; email: string; role?: string | null };
  products: HeldProduct[];
  disclaimer: string;
};

export type ContractError = {
  code: string;
  message: string;
  section?: string;
  numbers?: string[];
};

export type DraftChunk = {
  id: string;
  section: string;
  text: string;
};

export type Draft = {
  id: string;
  version: number;
  status: string;
  markdown: string;
  source_document_id: string | null;
  contract_errors: ContractError[];
  citations: number[];
  chunks: DraftChunk[];
  gate?: GateResult;
};

export type GateQuestion = {
  question: string;
  expected_slug: string;
  expected_section: string;
  passed: boolean;
  reason: string | null;
  top_hits: {
    slug: string | null;
    section: string | null;
    similarity: number | null;
  }[];
  best_dense_similarity: number;
};

export type GateResult = {
  ok: boolean;
  questions: GateQuestion[];
};

export type PreviewResult = GateResult & {
  contract_errors: ContractError[];
  chunks: DraftChunk[];
};

export type AdminVersion = {
  id: string;
  product_id: string;
  version: number;
  status: string;
  contract_errors: ContractError[];
  created_at?: string;
  published_at?: string | null;
};

export type ProductStatus = 'active' | 'discontinued';

export type AdminProduct = {
  id: string;
  slug: string;
  product: string;
  code: string;
  category: string;
  status: ProductStatus;
  versions: AdminVersion[];
};

export type ProductInput = {
  product: string;
  code: string;
  category: string;
  status: ProductStatus;
};

export type AnswerKind = 'answer' | 'refused' | 'unsupported';

export type Role = 'user' | 'assistant';

export type ChatMessage = {
  id: string;
  role: Role;
  text: string;
  kind?: AnswerKind;
  sources?: Source[];
  citationsValid?: boolean;
  hasGap?: boolean;
  status: 'streaming' | 'done' | 'error';
  error?: string;
};

export type StreamEvent =
  | {
      type: 'meta';
      kind: AnswerKind;
      sources: Source[];
      gate_passed: boolean;
      best_dense: number;
      matched_products: string[];
    }
  | { type: 'delta'; text: string }
  | {
      type: 'done';
      text: string;
      kind: AnswerKind;
      citations: number[];
      citations_valid: boolean;
      has_gap: boolean;
      model?: string | null;
    }
  | { type: 'error'; message: string; detail?: string };
