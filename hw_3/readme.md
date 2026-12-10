# ДЗ3. Витрина `dm.cbr_daily` и дашборд Superset (курсы ЦБ РФ)

Продолжение [ДЗ2](../hw_2/README.md): тот же источник ЦБ РФ, тот же ODS/DDS
(`stg.cbr_rates` → `ods.cbr_rates` → `dds.fct_cbr_rates`, SCD2). В ДЗ3 добавлена
аналитическая витрина `dm.cbr_daily` и дашборд Superset.

## Потребитель и вопросы
Аналитик финансового отдела / трейдер. Вопросы:
1. Как менялся курс USD и EUR к рублю по дням?
2. Какая валюта укрепилась/ослабла сильнее за период (топ-5 по `change_pct`)?
3. Каков средний курс USD за период и его волатильность?

## Гранулярность, ключ, метрики
- `dm.cbr_daily` — **table** (incremental), гранулярность **день × валюта**, ключ `(record_date, currency_code)`.
- Измерения: `record_date`, `currency_code`, `currency_name`.
- Метрики: `value` (курс к 1 единице валюты), `prev_value` (`LAG`), `change_abs`, `change_pct` (%), `is_period_max`, `volatility_30d` (`STDDEV` за 30 дней).
- Фильтры: `is_current = true` (актуальная версия SCD2), `value > 0`, `nominal > 0`; приведение `value / nominal` (JPY 100 → 1, VND 10000 → 1).

## Физическая реализация и обновление
- **table, incremental** (`unique_key=['record_date','currency_code']`, `delete+insert`): BI делает много запросов с фильтрами; view поверх SCD2 был бы медленным. Инкремент пересчитывает только `max(record_date) - 3 day`. Полный пересчёт — `dbt build --full-refresh`.
- Обновление: `fetch_cbr.py <date>` → `dbt build` (snapshot + `cbr_daily`).

## Схема пути данных
`stg.cbr_rates` → `ods.cbr_rates` → `dds.fct_cbr_rates` (SCD2) → **`dm.cbr_daily`** (витрина) → Superset dataset `dm.cbr_daily` → дашборд `/superset/dashboard/hw3-cbr/`.

## Запуск
```bash
cp .env.example .env
docker compose build tools superset
docker compose up -d postgres
docker compose run --rm superset-init
docker compose up -d superset
docker compose exec postgres psql -U de_user -d marketing -c "create role bi_reader login password 'bi_password'; grant usage on schema dm to bi_reader; grant select on all tables in schema dm to bi_reader; alter default privileges in schema dm grant select on tables to bi_reader;"
docker compose run --rm --entrypoint python tools /app/scripts/fetch_cbr.py 2026-11-21
docker compose run --rm --entrypoint python tools /app/scripts/fetch_cbr.py 2026-11-22
docker compose run --rm --entrypoint python tools /app/scripts/fetch_cbr.py 2026-11-23
docker compose run --rm tools dbt build
docker compose exec superset python /app/course_scripts/setup_bi.py
Superset: http://localhost:13000 (teacher / Course_demo_2026!), дашборд hw3-cbr.

DBeaver: localhost:15432, marketing, de_user / de_password.

Чтение витрины
sql
SELECT * FROM dm.cbr_daily WHERE currency_code='USD' ORDER BY record_date;
SELECT COUNT(*), COUNT(DISTINCT (record_date, currency_code)) FROM dm.cbr_daily;  -- 162 / 162
Проверки
dbt test: unique/not_null на cbr_rate_key (stg), record_date/channel (dm), not_null value; generic reconcile_rates (сверка SUM(value) с fct_cbr_rates), nonnegative_metrics.

Намеренное нарушение: дубль в dm.cbr_daily → reconcile_rates FAIL (evidence/dq_failure.txt). Восстановление — dbt build --full-refresh.

Сверка BI с SQL: USD → avg=84.1498, max=84.5, min=83.7995 (evidence/bi_check_usd.txt) — совпадает с карточками при фильтре «Валюта» = USD.

Доп. часть: инкремент (+1)
dm.cbr_daily — incremental. Демо на 23-м пакете (sample_data/cbr_2026-11-23.json, USD=85.0):

до: 108 строк (21-е, 22-е), evidence/incremental_before_keys.txt;

+23-е → 162 строки, USD prev=84.5, change_pct=0.59 (evidence/incremental_23.txt);

повтор 23-го → 162/162, без дублей (evidence/incremental_after_keys.txt).

Скриншоты дашборда
evidence/dashboard.png — общий вид (3 KPI + «Курс USD по дням» + «Топ-5 валют»).

evidence/dashboard_filter_usd.png — фильтр «Валюта» = USD (KPI: avg=84.1498, max=84.5, min=83.7995).

Секреты
.env в Git не публикуется (.gitignore). Вход — .env.example. Superset-пользователь teacher / Course_demo_2026! — учебный.

Evidence
evidence/: cbr_daily_keys.txt, cbr_daily_usd_eur.txt, bi_check_usd.txt, dq_failure.txt, incremental_before_keys.txt, incremental_23.txt, incremental_after_keys.txt, dashboard.png, dashboard_filter_usd.png.
