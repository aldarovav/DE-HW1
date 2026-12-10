{{ config(materialized='view') }}
-- ODS: типизированный текущий срез (схема ods создаётся init/002_ods.sql).
select
    record_date,
    currency_code,
    currency_name,
    nominal,
    value,
    cbr_rate_key,
    row_hash,
    snapshot_id,
    loaded_at
from {{ ref('stg_cbr_rates') }}

