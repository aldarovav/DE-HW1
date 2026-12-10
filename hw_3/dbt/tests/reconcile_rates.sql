with actual as (
    select sum(value) as value_sum, count(*) as n
    from {{ ref('cbr_daily') }}
),
expected as (
    select sum(value / nullif(nominal,0)) as value_sum, count(*) as n
    from {{ ref('fct_cbr_rates') }}
    where is_current = true and value > 0 and nominal > 0
)
select a.* from actual a join expected e on true
where a.value_sum is distinct from e.value_sum or a.n != e.n
