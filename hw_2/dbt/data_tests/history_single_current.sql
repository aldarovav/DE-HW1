-- У одного бизнес-ключа не может быть больше одной актуальной версии.
select cbr_rate_key
from {{ ref('fct_cbr_rates') }}
where is_current
group by cbr_rate_key
having count(*) > 1
