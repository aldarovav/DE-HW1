{{ config(materialized='view') }}
-- DDS: SCD2-история, читаемые имена колонок.
select dbt_scd_id         as version_key,
       cbr_rate_key,
       record_date,
       currency_code,
       currency_name,
       nominal,
       value,
       row_hash,
       snapshot_id,
       loaded_at,
       dbt_valid_from     as valid_from,
       dbt_valid_to       as valid_to,
       (dbt_valid_to is null) as is_current
from {{ ref('cbr_rates_history') }}

