-- Только актуальные версии (is_current=true): одна строка на cbr_rate_key.
select * from {{ ref('fct_cbr_rates') }} where is_current
