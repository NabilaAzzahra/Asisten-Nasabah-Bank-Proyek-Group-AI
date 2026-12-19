-- Slugs removed from the served Catalog. Seeding skips these, so deleting a
-- Baked Product survives a backend restart instead of being recreated.
create table if not exists public.deleted_products (
    slug text primary key,
    deleted_at timestamptz not null default now()
);

alter table public.deleted_products enable row level security;

-- Delete the Product (versions, chunks, eval cases, publications cascade) and
-- retire its slug in one transaction.
create or replace function public.delete_product(p_product_id uuid)
returns text
language plpgsql
security invoker
set search_path = public
as $$
declare
    v_slug text;
begin
    delete from public.products
    where id = p_product_id
    returning slug into v_slug;

    if v_slug is null then
        raise exception 'product not found' using errcode = 'P0002';
    end if;

    insert into public.deleted_products (slug) values (v_slug);
    return v_slug;
end;
$$;

revoke all on function public.delete_product(uuid)
    from public, anon, authenticated;
grant execute on function public.delete_product(uuid)
    to service_role;
