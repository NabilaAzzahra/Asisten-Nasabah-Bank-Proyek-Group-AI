-- Atomic publish: replace the product's chunks, archive the old version, and
-- publish the new one in a single transaction. Republishing an archived
-- version is the rollback path.
create or replace function public.publish_version(
    p_version_id uuid,
    p_chunks jsonb
)
returns jsonb
language plpgsql
as $$
declare
    v public.product_versions;
    c jsonb;
begin
    select * into v
      from public.product_versions
     where id = p_version_id
     for update;
    if not found then
        raise exception 'version % not found', p_version_id;
    end if;
    if v.contract_errors <> '[]'::jsonb then
        raise exception 'version % has contract errors', p_version_id;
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

    return to_jsonb(v);
end;
$$;
