-- Backend-only RPCs: the anon/authenticated API roles lose EXECUTE, and each
-- function pins its own search path. A future create-or-replace must repeat the
-- pin, because replacing a function clears its ALTER-set configuration.

alter function public.match_chunks(extensions.vector, jsonb, integer)
    security invoker
    set search_path = public, extensions;

alter function public.publish_version(uuid, jsonb, uuid)
    security invoker
    set search_path = public, extensions;

alter function public.update_product(uuid, text, text, text, text)
    security invoker
    set search_path = public, extensions;

revoke all on function public.match_chunks(extensions.vector, jsonb, integer)
    from public, anon, authenticated;
revoke all on function public.publish_version(uuid, jsonb, uuid)
    from public, anon, authenticated;
revoke all on function public.update_product(uuid, text, text, text, text)
    from public, anon, authenticated;

grant execute on function public.match_chunks(extensions.vector, jsonb, integer)
    to service_role;
grant execute on function public.publish_version(uuid, jsonb, uuid)
    to service_role;
grant execute on function public.update_product(uuid, text, text, text, text)
    to service_role;
