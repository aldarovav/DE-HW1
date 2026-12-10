{% snapshot cbr_rates_history %}
{{ config(
    target_schema='dds',
    unique_key='cbr_rate_key',
    strategy='check',
    check_cols=['row_hash'],
    invalidate_hard_deletes=true
) }}
select * from {{ ref('ods_cbr_rates') }}
{% endsnapshot %}
