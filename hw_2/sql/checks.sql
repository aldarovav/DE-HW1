-- ============================================================
-- Проверка после запуска DAG cbr_rates_etl
-- ============================================================

-- 1. COUNT по слоям
select 'stg.cbr_rates'          as layer, count(*) as rows from stg.cbr_rates
union all
select 'ods.cbr_rates',                    count(*) from ods.cbr_rates
union all
select 'dds.fct_cbr_rates',            count(*) from dds.fct_cbr_rates
union all
select 'dds current (is_current)',         count(*) from dds.fct_cbr_rates where is_current;

-- 2. Состояние pipeline
select snapshot_id, as_of, built_at
from stg.batches
order by as_of;

select snapshot_id, owner, started_at
from stg.pipeline_state;

-- 3. USD: все версии (SCD2)
select record_date, currency_code, value,
       valid_from, valid_to, is_current
from dds.fct_cbr_rates
where currency_code = 'USD'
order by record_date, valid_from;

-- 4. Уникальность ключей (должно быть 0)
select 'duplicates in ods' as check_name, count(*) as violations
from (select cbr_rate_key from ods.cbr_rates group by cbr_rate_key having count(*) > 1) t
union all
select 'duplicates current', count(*)
from (select cbr_rate_key from dds.fct_cbr_rates where is_current
      group by cbr_rate_key having count(*) > 1) t
union all
select 'overlapping versions', count(*)
from dds.fct_cbr_rates a
join dds.fct_cbr_rates b
  on a.cbr_rate_key = b.cbr_rate_key and a.version_key < b.version_key
where a.valid_from < coalesce(b.valid_to, 'infinity'::timestamptz)
  and b.valid_from < coalesce(a.valid_to, 'infinity'::timestamptz);


