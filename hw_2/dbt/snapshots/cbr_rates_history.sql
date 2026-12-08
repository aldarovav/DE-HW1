{% snapshot cbr_rates_history %}
{{ config(
    target_schema='dds',
    unique_key='cbr_rate_key',
    strategy='check',
    check_cols=['row_hash'],
    invalidate_hard_deletes=true
) }}
-- SCD2: одна версия = одно состояние валюты на дату.
-- Новая версия появляется только при изменении row_hash (value или nominal).
-- valid_from / valid_to / is_current — стандартные колонки dbt snapshot.
select * from {{ ref('ods_cbr_rates') }}
{% endsnapshot %}
