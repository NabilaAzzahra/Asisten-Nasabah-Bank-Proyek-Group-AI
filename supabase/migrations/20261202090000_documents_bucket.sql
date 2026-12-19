-- Private bucket for the PDFs analysts upload. No policies: service_role only.
insert into storage.buckets (id, name, public)
values ('documents', 'documents', false)
on conflict (id) do nothing;
