-- Publications serialize on the Product row and leave a history record.

create table if not exists public.publications (
    id           uuid primary key default gen_random_uuid(),
    product_id   uuid not null references public.products(id) on delete cascade,
    version_id   uuid not null references public.product_versions(id) on delete cascade,
    published_by uuid references auth.users(id) on delete set null,
    published_at timestamptz not null default now()
);

create index if not exists publications_product_published
    on public.publications (product_id, published_at desc);

alter table public.publications enable row level security;

-- The old two-argument function would remain as an overload.
drop function if exists public.publish_version(uuid, jsonb);

create or replace function public.publish_version(
    p_version_id uuid,
    p_chunks jsonb,
    p_published_by uuid default null
)
returns jsonb
language plpgsql
as $$
declare
    v public.product_versions;
    v_product_id uuid;
    c jsonb;
begin
    select product_id into v_product_id
      from public.product_versions
     where id = p_version_id;
    if not found then
        raise exception 'version % not found', p_version_id
            using errcode = 'P0002';
    end if;

    -- Serialize Publications of one Product. Lock the Product first so two
    -- concurrent publishes of different versions cannot deadlock.
    perform 1
      from public.products
     where id = v_product_id
       for update;

    -- Re-read after the wait: another Publication may have just won.
    select * into v
      from public.product_versions
     where id = p_version_id
       for update;
    if v.status not in ('draft', 'archived') then
        raise exception 'version % is % and cannot be published',
            p_version_id, v.status
            using errcode = 'P0001';
    end if;
    if v.contract_errors <> '[]'::jsonb then
        raise exception 'version % has contract errors', p_version_id
            using errcode = 'P0003';
    end if;

    update public.product_versions
       set status = 'archived'
     where product_id = v.product_id
       and status = 'published'
       and id <> p_version_id;

    -- Chunk ids are product-scoped (slug::section), so old versions must go
    -- before the new chunks are inserted. Rollback rebuilds them from markdown.
    delete from public.chunks ch
     using public.product_versions pv
     where ch.product_version_id = pv.id
       and pv.product_id = v.product_id;

    for c in select * from jsonb_array_elements(p_chunks)
    loop
        insert into public.chunks (
            id, product_version_id, slug, section, text,
            embedding_text, bm25_text, metadata, embedding
        ) values (
            c->>'id', p_version_id, c->>'slug', c->>'section', c->>'text',
            c->>'embedding_text', c->>'bm25_text', c->'metadata',
            (c->>'embedding')::vector
        );
    end loop;

    update public.product_versions
       set status = 'published', published_at = now()
     where id = p_version_id
     returning * into v;

    insert into public.publications (product_id, version_id, published_by)
    values (v.product_id, v.id, p_published_by);

    return to_jsonb(v);
end;
$$;
