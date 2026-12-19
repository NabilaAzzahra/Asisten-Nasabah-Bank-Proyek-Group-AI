-- CI stand-in for the storage service.
--
-- The `supabase/postgres` image ships the storage schema and its role, but the
-- `storage.buckets` table is created by storage-api on boot. CI runs the
-- migrations against the bare database, so this file declares the minimum the
-- migrations touch. A migration that needs another column fails loudly here,
-- which is the signal to extend this file rather than to loosen the check.
create schema if not exists storage;

create table if not exists storage.buckets (
    id text primary key,
    name text not null,
    public boolean not null default false
);

-- `supabase db push` runs the migration SQL as `postgres`; this file and the
-- assertions connect as `supabase_admin`, which owns the storage schema in the
-- image.
grant usage on schema storage to postgres;
grant select, insert, update, delete on storage.buckets to postgres;
