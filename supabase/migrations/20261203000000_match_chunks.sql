-- Dense retrieval over pgvector. Same shape the Chroma path returned:
-- id, text, metadata, cosine similarity.
create or replace function public.match_chunks(
    query_embedding vector(768),
    "filter" jsonb default '{}'::jsonb,
    k integer default 8
)
returns table (
    id text,
    text text,
    metadata jsonb,
    similarity double precision
)
language plpgsql
as $$
begin
    -- HNSW post-filters WHERE clauses; iterative scan keeps k rows after filtering.
    set local hnsw.iterative_scan = relaxed_order;
    return query
    select
        c.id,
        c.text,
        c.metadata,
        1 - (c.embedding <=> query_embedding) as similarity
    from public.chunks c
    where c.embedding is not null
      and ("filter" = '{}'::jsonb or c.metadata @> "filter")
    order by c.embedding <=> query_embedding
    limit k;
end;
$$;
