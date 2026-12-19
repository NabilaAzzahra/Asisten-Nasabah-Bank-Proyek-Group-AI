-- Runs against a database that has every migration applied, and proves the
-- rules the backend relies on really come from those migrations. The backend
-- unit tests exercise the same rules against an in-memory fake, so this file
-- is the only check that the SQL and the code agree.
--
-- Connect as a role that bypasses row level security (`supabase_admin` in the
-- supabase/postgres image); everything here is rolled back.
begin;

-- A Product code is unique ignoring case.
insert into public.products (slug, product, code, category)
values ('ci-probe-a', 'Probe A', 'BNS-CI-001', 'tabungan');

do $$
begin
    insert into public.products (slug, product, code, category)
    values ('ci-probe-b', 'Probe B', 'bns-ci-001', 'tabungan');
    raise exception 'a duplicate Product code was accepted';
exception
    when unique_violation then null;
end $$;

-- Deleting a Product retires its slug so the seed skips it on restart.
select public.delete_product(id) from public.products where slug = 'ci-probe-a';

do $$
begin
    if exists (select 1 from public.products where slug = 'ci-probe-a') then
        raise exception 'delete_product left the Product in the catalog';
    end if;
    if not exists (select 1 from public.deleted_products where slug = 'ci-probe-a') then
        raise exception 'delete_product did not retire the slug';
    end if;
end $$;

-- A signup gets the three starter Holdings, with distinct Account Numbers.
-- The trigger only inserts Products that exist, so seed the starter set first.
insert into public.products (slug, product, code, category)
values
    ('tabungan-nusantara', 'Tabungan Nusantara', 'BNS-CI-STARTER-1', 'tabungan'),
    ('kartu-kredit-nusantara-gold', 'Kartu Kredit Nusantara Gold', 'BNS-CI-STARTER-2', 'kartu_kredit'),
    ('deposito-nusantara-6-bulan', 'Deposito Berjangka Nusantara 6 Bulan', 'BNS-CI-STARTER-3', 'deposito')
on conflict (slug) do nothing;

insert into auth.users (id, email)
values ('00000000-0000-0000-0000-00000000c101', 'ci-starter@example.com');

do $$
declare
    held integer;
    accounts integer;
    slugs text[];
begin
    select count(*), count(distinct account_no), array_agg(slug order by slug)
      into held, accounts, slugs
      from public.user_products
     where user_id = '00000000-0000-0000-0000-00000000c101';
    if held <> 3 then
        raise exception 'signup created % starter Holdings, expected 3', held;
    end if;
    if slugs <> array[
        'deposito-nusantara-6-bulan',
        'kartu-kredit-nusantara-gold',
        'tabungan-nusantara'
    ] then
        raise exception 'signup created the wrong starter Holdings: %', slugs;
    end if;
    if accounts <> 3 then
        raise exception 'starter Holdings share an Account Number';
    end if;
end $$;

-- Legacy cutover accounts bring their own holdings, so they get none.
insert into auth.users (id, email, raw_user_meta_data)
values (
    '00000000-0000-0000-0000-00000000c102',
    'ci-legacy@example.com',
    '{"legacy": "true"}'::jsonb
);

do $$
begin
    if exists (
        select 1 from public.user_products
         where user_id = '00000000-0000-0000-0000-00000000c102'
    ) then
        raise exception 'a legacy account was given starter Holdings';
    end if;
end $$;

-- Analyst emails are created by the operator and use the analyst panel.
insert into public.reserved_analyst_emails (email)
values ('ci-analyst@example.com');

insert into auth.users (id, email)
values ('00000000-0000-0000-0000-00000000c103', 'ci-analyst@example.com');

do $$
begin
    if exists (
        select 1 from public.user_products
         where user_id = '00000000-0000-0000-0000-00000000c103'
    ) then
        raise exception 'an Analyst account was given starter Holdings';
    end if;
end $$;

rollback;
