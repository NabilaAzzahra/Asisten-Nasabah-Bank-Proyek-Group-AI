-- Every new signup lands with the three Products the signup page promises.
-- Supabase has no after-user-created auth hook, so this trigger runs inside the
-- signup transaction: if it fails, the signup fails.
--
-- STARTER_SLUGS in backend/app/catalog.py lists the same three slugs for the
-- sidebar order. Keep them in sync.

create or replace function public.grant_starter_holdings()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
begin
    -- Legacy cutover accounts bring their own holdings from the old app.db.
    if (new.raw_user_meta_data ->> 'legacy') = 'true' then
        return new;
    end if;

    -- Analysts are created by the operator and use the analyst panel.
    if exists (
        select 1
          from public.reserved_analyst_emails
         where email = lower(new.email)
    ) then
        return new;
    end if;

    insert into public.user_products (user_id, slug, account_no, opened_at)
    select new.id,
           product.slug,
           '8' || lpad((floor(random() * 1000000000))::bigint::text, 9, '0'),
           to_char(now() at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"')
      from public.products product
     where product.slug in (
               'tabungan-nusantara',
               'kartu-kredit-nusantara-gold',
               'deposito-nusantara-6-bulan'
           )
       and product.status = 'active'
    on conflict (user_id, slug) do nothing;

    return new;
end;
$$;

revoke execute on function public.grant_starter_holdings()
    from public, anon, authenticated;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
    after insert on auth.users
    for each row execute function public.grant_starter_holdings();
