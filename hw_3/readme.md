# ДЗ3. Аналитическая витрина dm.cbr_daily и дашборд Superset

Продолжение [ДЗ2](../hw_2/README.md): тот же источник ЦБ РФ, тот же ODS/DDS
(stg.cbr_rates → ods.cbr_rates → dds.fct_cbr_rates, SCD2). В ДЗ3 добавлена
аналитическая витрина dm.cbr_daily и дашборд Superset.

## 1. Проектирование аналитического результата

**Потребитель:** аналитик финансового отдела или трейдер, следящий за курсами валют ЦБ РФ.

**Вопросы:**
1. Как менялся курс USD и EUR к рублю по дням за выбранный период?
2. Какая валюта укрепилась/ослабла сильнее за период топ-5 по change_pct?
3. Каков средний курс USD за период и его волатильность min/max/stddev?

**Гранулярность:** день × валюта, одна строка соответствует одной валюте на одну дату.
**Ключ:** (record_date, currency_code) — уникален.
**Измерения:** record_date, currency_code, currency_name.
**Показатели:**
- value — курс валюты к рублю как публикует ЦБ);
- prev_value — LAG(value) по currency_code;
- change_abs — абсолютное изменение ₽;
- change_pct — относительное изменение %;
- is_period_max — флаг «максимум за период»;
- volatility_30d — STDDEV за 30 дней.

**Фильтры:** is_current = true (актуальная версия SCD2), value > 0, nominal > 0.

**Правила расчета:** value — из dds.fct_cbr_rates актуальная версия; prev_value — LAG по currency_code (если предыдущего дня нет — NULL); change_pct — ROUND(100*(value-prev)/prev, 2); is_period_max — value = MAX(value) OVER (PARTITION BY currency_code); volatility_30d — STDDEV за 30 предшествующих строк, ROUND(..., 4).

**Физическая реализация:** dm.cbr_daily — **table, incremental** (unique_key=['record_date','currency_code'], delete+insert). BI делает много запросов с фильтрами; view поверх SCD2 был бы медленным. Инкремент пересчитывает только max(record_date) - 3 дня окно для пересчетов ЦБ. Полный пересчет — dbt build --full-refresh.

**Обновление:** fetch_cbr.py <date> → dbt build (snapshot + cbr_daily).

**Схема пути данных:** stg.cbr_rates → ods.cbr_rates → dds.fct_cbr_rates (SCD2) → **dm.cbr_daily** (витрина) → Superset dataset dm.cbr_daily → дашборд /superset/dashboard/hw3-cbr/.

---

## 2. Работающая витрина

**Код:**
- dbt/models/stg/stg_cbr_rates.sql — типизация, row_hash.
- dbt/models/ods/ods_cbr_rates.sql — ODS.
- dbt/snapshots/cbr_rates_history.sql — SCD2.
- dbt/models/dds/fct_cbr_rates.sql — SCD2-история.
- dbt/models/dm/cbr_daily.sql — витрина.
- dbt/tests/reconcile_rates.sql — сверка SUM(value/nominal) с dds.

**Команды построения:**
bash
docker compose run --rm tools dbt build
Строки и ключи (evidence): evidence/cbr_daily_keys.txt (162 / 162), evidence/cbr_daily_usd_eur.txt, evidence/cbr_daily_full.txt (235 дней, 54 валюты).

Повтор: evidence/incremental_before_keys.txt (162/162), evidence/incremental_after_keys.txt (162/162) — без дублей.

Обновление: dbt build (полный) или инкремент (dbt build --select cbr_daily).

3. Базовый дашборд Superset
Подключение: Superset (BI) → dm.cbr_daily. URL: http://localhost:13000/superset/dashboard/hw3-cbr/ (логин teacher / Course_demo_2026!).

Карточки:

Средний курс USD за период, ₽ — KPI.

Максимальный курс USD, ₽ — KPI.

Минимальный курс USD, ₽ — KPI.

Курс USD по дням — динамика (line).

Топ-5 валют по изменению за день, % — сравнение (bar).

Топ-5 валют по волатильности 30д — сравнение (bar).

Фильтр: «Валюта» (currency_code), default USD. Применяется к KPI и «Курс USD по дням», не применяется к «Топ-5» (сравнение всех валют). Проверка: при USD KPI avg=84.1498, max=84.5, min=83.7995 (совпадает с evidence/bi_check_usd.txt).

Единицы измерения: ₽ для курса, % для change_pct.

Расчет метрик: avg_value = AVG(value), max_value = MAX(value), min_value = MIN(value), max_change_pct = MAX(change_pct) — по фильтру «Валюта».

Скриншоты: evidence/dashboard.png (общий вид), evidence/dashboard_filter_usd.png (фильтр USD).

4. Корректность и воспроизводимость
Проверки структуры и показателя:

dbt test (schema.yml + tests): unique/not_null на cbr_rate_key, record_date, value; reconcile_rates — сверка SUM(value/nominal) витрины с dds.fct_cbr_rates; nonnegative_metrics — value > 0, change_pct > -100.

Намеренное нарушение: INSERT дубля в dm.cbr_daily → reconcile_rates FAIL (evidence/dq_failure.txt). Восстановление: dbt build --full-refresh.

Сверка BI с SQL: фильтр «Валюта» = USD → evidence/bi_check_usd.txt (avg=84.1498, max=84.5, min=83.7995) — совпадает с KPI дашборда.

Повтор: evidence/incremental_before_keys.txt (162/162) и evidence/incremental_after_keys.txt (162/162) — повтор не искажает итог.

Запуск после клонирования:

bash
cd hw_3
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
Superset: http://localhost:13000 (teacher / Course_demo_2026!).

DBeaver: localhost:15432, marketing, de_user / de_password.

Доп. часть: инкремент (+1)
dm.cbr_daily — incremental (unique_key=['record_date','currency_code'], delete+insert, окно max(record_date)-3 day). Демо на 23-м пакете:

до: 108 строк (21-е, 22-е) — evidence/incremental_before_keys.txt;

+23-е → 162 строки, USD prev=84.5, change_pct=0.59 — evidence/incremental_23.txt;

повтор 23-го → 162/162, без дублей — evidence/incremental_after_keys.txt.