-- A Product code identifies a Product in the catalog; keep it unique ignoring
-- case, matching the Analyst forms' duplicate check.
do $$
declare
    duplicate_code text;
begin
    select lower(code) into duplicate_code
      from public.products
     group by lower(code)
    having count(*) > 1
     limit 1;
    if duplicate_code is not null then
        raise exception
            'Duplicate product code %, resolve it before applying this migration',
            duplicate_code;
    end if;
end $$;

create unique index if not exists products_code_lower_key
    on public.products (lower(code));
