-- Data pipeline schema. RLS is on everywhere with no policies: only the
-- backend's service_role key reads or writes these tables.

set search_path = public, extensions;

create extension if not exists vector with schema extensions;

create table if not exists public.products (
    id         uuid primary key default gen_random_uuid(),
    slug       text not null unique,
    product    text not null,
    code       text not null,
    category   text not null,
    status     text not null default 'active'
                   check (status in ('active', 'discontinued')),
    created_at timestamptz not null default now()
);

create table if not exists public.source_documents (
    id           uuid primary key default gen_random_uuid(),
    filename     text not null,
    sha256       text not null unique,
    page_count   integer not null,
    storage_path text not null,
    uploaded_by  uuid references auth.users(id) on delete set null,
    uploaded_at  timestamptz not null default now()
);

create table if not exists public.product_versions (
    id                 uuid primary key default gen_random_uuid(),
    product_id         uuid not null references public.products(id) on delete cascade,
    version            integer not null,
    markdown           text not null,
    status             text not null default 'draft'
                           check (status in ('draft', 'published', 'archived')),
    source_document_id uuid references public.source_documents(id) on delete set null,
    contract_errors    jsonb not null default '[]'::jsonb,
    created_by         uuid references auth.users(id) on delete set null,
    created_at         timestamptz not null default now(),
    published_at       timestamptz,
    unique (product_id, version)
);

-- A product has at most one served (published) version.
create unique index if not exists product_versions_one_published
    on public.product_versions (product_id)
    where status = 'published';

create table if not exists public.chunks (
    id                 text primary key,
    product_version_id uuid not null references public.product_versions(id) on delete cascade,
    slug               text not null,
    section            text not null,
    text               text not null,
    embedding_text     text not null,
    bm25_text          text not null,
    metadata           jsonb not null default '{}'::jsonb,
    embedding          vector(768)
);

create index if not exists chunks_embedding_hnsw
    on public.chunks using hnsw (embedding vector_cosine_ops);

create table if not exists public.eval_cases (
    id               uuid primary key default gen_random_uuid(),
    product_id       uuid not null references public.products(id) on delete cascade,
    question         text not null,
    expected_slug    text not null,
    expected_section text not null,
    created_at       timestamptz not null default now()
);

create table if not exists public.user_products (
    user_id    uuid not null references auth.users(id) on delete cascade,
    slug       text not null,
    account_no text not null,
    status     text not null default 'active',
    opened_at  text not null,
    primary key (user_id, slug)
);

alter table public.products enable row level security;
alter table public.source_documents enable row level security;
alter table public.product_versions enable row level security;
alter table public.chunks enable row level security;
alter table public.eval_cases enable row level security;
alter table public.user_products enable row level security;

reset search_path;
