-- Интервалы версий SCD2 не должны пересекаться.
select a.version_key
from {{ ref('fct_cbr_rates') }} a
join {{ ref('fct_cbr_rates') }} b
  on a.cbr_rate_key = b.cbr_rate_key
 and a.version_key < b.version_key
where a.valid_from < coalesce(b.valid_to, 'infinity'::timestamptz)
  and b.valid_from < coalesce(a.valid_to, 'infinity'::timestamptz)
