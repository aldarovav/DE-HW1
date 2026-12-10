{{ config(alias='cbr_daily', materialized='incremental', unique_key=['record_date','currency_code'], incremental_strategy='delete+insert') }}
-- Витрина: день × валюта, курс приведён к 1 единице валюты.
with base as (
    select record_date,
           currency_code,
           currency_name,
           value / nullif(nominal, 0) as value
    from {{ ref('fct_cbr_rates') }}
    where is_current = true
      and value > 0
      and nominal > 0
)
select record_date,
       currency_code,
       currency_name,
       value,
       lag(value) over w                                           as prev_value,
       value - lag(value) over w                                   as change_abs,
       round(100.0 * (value - lag(value) over w) / nullif(lag(value) over w, 0), 2) as change_pct,
       value = max(value) over (partition by currency_code)        as is_period_max,
       round(stddev(value) over (partition by currency_code order by record_date rows between 29 preceding and current row), 4) as volatility_30d
from base
where 1=1
{% if is_incremental() %}
  and record_date >= (select coalesce(max(record_date), '1900-01-01'::date) - interval '3 day' from {{ this }})
{% endif %}
window w as (partition by currency_code order by record_date)





