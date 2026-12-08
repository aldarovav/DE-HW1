{{ config(alias='cbr_rates') }}
-- ODS: типизация текущего пакета ЦБ + стабильный ключ + row_hash для SCD2.
with typed as (
    select c.snapshot_id,
           b.as_of,
           b.loaded_at,
           c.record_date::date         as record_date,
           c.currency_code,
           c.currency_name,
           c.nominal::integer          as nominal,
           c.value::numeric(10,4)      as value
    from {{ source('stg', 'cbr_rates') }} c
    join {{ source('stg', 'batches') }} b using (snapshot_id)
)
select *,
       record_date || ':' || currency_code              as cbr_rate_key,
       md5(jsonb_build_array(value, nominal)::text)     as row_hash
from typed

