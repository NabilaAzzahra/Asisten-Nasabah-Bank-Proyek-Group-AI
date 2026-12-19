import type {
  AdminProduct,
  ChatMessage,
  Draft,
  Me,
  PreviewResult,
  ProductInput,
  StreamEvent,
} from './types';

export class UnauthorizedError extends Error {}
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
    readonly details?: unknown,
  ) {
    super(message);
  }
}

async function parseError(response: Response): Promise<ApiError> {
  let message = 'Terjadi kesalahan. Silakan coba lagi.';
  let code: string | undefined;
  let details: unknown;
  try {
    const body = await response.json();
    if (body?.error?.message) message = body.error.message;
    if (body?.error?.code) code = body.error.code;
    else if (typeof body?.detail === 'string') message = body.detail;
    else if (typeof body?.detail?.message === 'string') {
      message = body.detail.message;
      details = body.detail;
    }
  } catch {
    /* non-JSON error body */
  }
  return new ApiError(message, response.status, code, details);
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // Let the browser set the multipart boundary for FormData bodies.
  const isForm = init?.body instanceof FormData;
  const response = await fetch(path, {
    ...init,
    headers: isForm
      ? init?.headers
      : { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    credentials: 'same-origin',
    cache: 'no-store',
  });
  if (response.status === 401) throw new UnauthorizedError('unauthorized');
  if (!response.ok) throw await parseError(response);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export const api = {
  me: () => request<Me>('/api/me'),
  catalog: () => request<{ products: unknown[]; disclaimer: string }>('/api/catalog'),
  uploadDocument: (form: FormData) =>
    request<Draft>('/api/admin/documents', { method: 'POST', body: form }),
  adminProducts: () =>
    request<{ products: AdminProduct[] }>('/api/admin/products'),
  updateProduct: (id: string, input: ProductInput) =>
    request<AdminProduct>(`/api/admin/products/${id}`, {
      method: 'PUT',
      body: JSON.stringify(input),
    }),
  deleteProduct: (id: string) =>
    request<void>(`/api/admin/products/${id}`, { method: 'DELETE' }),
  version: (id: string) => request<Draft>(`/api/admin/versions/${id}`),
  previewVersion: (id: string) =>
    request<PreviewResult>(`/api/admin/versions/${id}/preview`),
  publishVersion: (id: string) =>
    request<Draft>(`/api/admin/versions/${id}/publish`, { method: 'POST' }),
  saveDraft: (id: string, markdown: string) =>
    request<Draft>(`/api/admin/versions/${id}`, {
      method: 'PUT',
      body: JSON.stringify({ markdown }),
    }),
  signup: (name: string, email: string, password: string) =>
    request<{ ok: boolean }>('/auth/signup', {
      method: 'POST',
      body: JSON.stringify({ name, email, password }),
    }),
  login: (email: string, password: string) =>
    request<{ ok: boolean }>('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),
  logout: () => request<{ ok: boolean }>('/auth/logout', { method: 'POST' }),
};

type Handlers = {
  onEvent: (event: StreamEvent) => void;
};

/**
 * POSTs the question and parses the SSE stream by hand.
 *
 * EventSource cannot POST or carry a body, so the stream is read off `fetch`.
 * Frames are separated by a blank line; only `data:` lines matter here.
 */
export async function streamChat(
  question: string,
  history: Pick<ChatMessage, 'role' | 'text'>[],
  { onEvent }: Handlers,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify({
      question,
      history: history.map(({ role, text }) => ({ role, content: text })),
    }),
    signal,
  });

  if (response.status === 401) throw new UnauthorizedError('unauthorized');
  if (!response.ok || !response.body) throw await parseError(response);

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf('\n\n');
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      boundary = buffer.indexOf('\n\n');

      const line = frame
        .split('\n')
        .find((candidate) => candidate.startsWith('data: '));
      if (!line) continue;
      try {
        onEvent(JSON.parse(line.slice(6)) as StreamEvent);
      } catch {
        /* ignore a malformed frame rather than killing the stream */
      }
    }
  }
}
