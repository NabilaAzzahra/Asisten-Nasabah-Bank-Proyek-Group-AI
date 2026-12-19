-- ANALYST_EMAILS is mirrored into this table at backend startup. The signup
-- hook rejects self-registration for these addresses, closing the hole where
-- anyone could register a configured Analyst email before the account existed.
-- Operators create Analyst accounts with the admin API, which does not run
-- signup hooks.

create table if not exists public.reserved_analyst_emails (
    email text primary key
);

alter table public.reserved_analyst_emails enable row level security;
revoke all on table public.reserved_analyst_emails from anon, authenticated;

create or replace function public.before_user_created(event jsonb)
returns jsonb
language plpgsql
security definer
set search_path = ''
as $$
begin
    if exists (
        select 1
          from public.reserved_analyst_emails
         where email = lower(event -> 'user' ->> 'email')
    ) then
        return jsonb_build_object(
            'error',
            jsonb_build_object(
                'message', 'Email ini hanya bisa didaftarkan oleh operator.',
                'http_code', 403
            )
        );
    end if;
    return '{}'::jsonb;
end;
$$;

grant execute on function public.before_user_created(jsonb) to supabase_auth_admin;
revoke execute on function public.before_user_created(jsonb)
    from public, anon, authenticated;

-- Replace the list in one transaction, so a crash or a bad insert never leaves
-- the table empty and disables the hook.
create or replace function public.sync_reserved_analyst_emails(p_emails text[])
returns void
language sql
security invoker
set search_path = public
as $$
    delete from public.reserved_analyst_emails where true;
    insert into public.reserved_analyst_emails(email)
    select distinct lower(trim(email))
      from unnest(p_emails) as email
     where trim(email) <> ''
    on conflict do nothing;
$$;

revoke execute on function public.sync_reserved_analyst_emails(text[])
    from public, anon, authenticated;
grant execute on function public.sync_reserved_analyst_emails(text[])
    to service_role;
