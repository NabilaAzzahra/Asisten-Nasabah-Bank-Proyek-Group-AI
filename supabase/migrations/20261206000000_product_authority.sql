-- The products row owns identity and status; edits go through this function.
create or replace function public.update_product(
    p_product_id uuid,
    p_product text,
    p_code text,
    p_category text,
    p_status text
)
returns jsonb
language plpgsql
as $$
declare
    v public.products;
begin
    -- The UPDATE itself locks the row, serializing with publish_version.
    update public.products
       set product = p_product,
           code = p_code,
           category = p_category,
           status = p_status
     where id = p_product_id
     returning * into v;
    if not found then
        raise exception 'product % not found', p_product_id
            using errcode = 'P0002';
    end if;

    -- Served Chunk metadata follows the row in the same transaction, so the
    -- catalog and source headers agree immediately.
    -- shortcut: embedding_text/bm25_text keep the old name until republish;
    -- re-embed on rename if renames become common.
    update public.chunks ch
       set metadata = ch.metadata || jsonb_build_object(
               'slug', v.slug,
               'product', v.product,
               'code', v.code,
               'category', v.category,
               'status', v.status
           )
      from public.product_versions pv
     where ch.product_version_id = pv.id
       and pv.product_id = p_product_id
       and pv.status = 'published';

    return to_jsonb(v);
end;
$$;

-- Publishing takes the served identity from the locked Product row, not the
-- draft front matter, so a concurrent identity change cannot slip through.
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
    p public.products;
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
    select * into p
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
            c->>'embedding_text', c->>'bm25_text',
            c->'metadata' || jsonb_build_object(
                'slug', p.slug,
                'product', p.product,
                'code', p.code,
                'category', p.category,
                'status', p.status
            ),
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
