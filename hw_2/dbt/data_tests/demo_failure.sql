-- При включённом флаге возвращаем строку нарушения: dbt test завершится ошибкой.
-- Обычно флаг false, запрос пустой. Включение и выключение: scripts/demo_failure.py.
select 'Учебная ошибка: выключите fail_dbt_check и повторите dbt_build' as reason
from {{ source('stg', 'demo_control') }}
where fail_dbt_check
