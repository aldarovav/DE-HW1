# HW1–HW3: курсы ЦБ РФ → PostgreSQL → Airflow + dbt → витрина + Superset

Репозиторий содержит все три домашних задания. Все ДЗ используют один источник — официальные курсы валют ЦБ РФ (`https://www.cbr-xml-daily.ru/daily_json.js`).

> **ДЗ1 (корень репозитория)**: REST API ЦБ РФ → MinIO → PostgreSQL (notebook).
> **ДЗ2 (`hw_2/`)**: оркестрация в Apache Airflow + dbt + SCD2.
> См. [hw_2/README.md](hw_2/README.md).
> **ДЗ3 (`hw_3/`)**: аналитическая витрина `dm.cbr_daily` + дашборд Superset.
> См. [hw_3/README.md](hw_3/README.md).

## Структура репозитория
- `init/`, `notebooks/`, `docker-compose.yml`, `requirements.txt` — **ДЗ1**.
- `hw_2/` — **ДЗ2**: Airflow DAG `cbr_rates_etl`, dbt-модели (stg/ods/dds + snapshot), SCD2.
- `hw_3/` — **ДЗ3**: dbt-модели (`stg`/`ods`/`dds`/`dm.cbr_daily`), Superset-дашборд, инкремент витрины.

## Быстрый старт
- **ДЗ1**: `docker compose up -d` → `notebooks/etl.ipynb`.
- **ДЗ2**: `cd hw_2 && cp .env.example .env && docker compose up -d --build` → http://localhost:18080 (admin/admin_local_only).
- **ДЗ3**: `cd hw_3 && cp .env.example .env && docker compose up -d postgres && docker compose run --rm superset-init && docker compose up -d superset && docker compose run --rm tools dbt build` → http://localhost:13000 (teacher/Course_demo_2026!).

---

# ДЗ1: REST API (ЦБ РФ) → MinIO → PostgreSQL

## Описание источника
**Источник:** Официальные курсы валют ЦБ РФ через стабильный REST API (`https://www.cbr-xml-daily.ru/daily_json.js`).

**Схема данных:**

| Поле | Тип | Описание |
|---|---|---|
| `record_date` | DATE | Дата установления курса (YYYY-MM-DD) |
| `currency_code` | VARCHAR(10) | Буквенный код валюты (например, USD, EUR) |
| `currency_name` | VARCHAR(100) | Наименование валюты |
| `nominal` | INT | Номинал (количество единиц валюты) |
| `value` | NUMERIC(10, 4) | Значение курса в рублях |

**Обоснование:** Курсы валют — эталонный справочный источник в финансовых DWH: он обновляется ежедневно, имеет стабильную схему и идеально подходит для демонстрации ежедневного инкрементального ingestion. Загрузка данных через MinIO landing zone повторяет реальный паттерн ELT: сырой snapshot в lake → нормализованная загрузка в warehouse.

---

## Схема целевой таблицы
Таблица `stg.cbr_rates` в PostgreSQL создается скриптом `init/init.sql`:

```sql
CREATE SCHEMA IF NOT EXISTS stg;

CREATE TABLE IF NOT EXISTS stg.cbr_rates (
    id SERIAL PRIMARY KEY,
    record_date DATE NOT NULL,
    currency_code VARCHAR(10) NOT NULL,
    currency_name VARCHAR(100) NOT NULL,
    nominal INT NOT NULL,
    value NUMERIC(10, 4) NOT NULL,
    loaded_at TIMESTAMP DEFAULT NOW(),
    UNIQUE (record_date, currency_code)
);

CREATE INDEX IF NOT EXISTS idx_cbr_rates_date ON stg.cbr_rates(record_date);
```

---

## Архитектура пайплайна

```mermaid
graph LR
    A[REST API ЦБ РФ] -->|requests.get + JSON| B[Notebook: Extract + Transform]
    B -->|boto3 put_object CSV| C[MinIO landing-zone]
    C -->|boto3 get_object| D[Notebook: Load]
    D -->|psycopg2 execute_values ON CONFLICT| E[PostgreSQL stg.cbr_rates]
```

---

## Инструкция по запуску

1. **Инфраструктура:** убедитесь, что Docker Desktop запущен, затем:
   ```bash
   docker compose up -d
   ```

2. **Конфигурация:** создайте `.env` на основе `.env.example` (включая `MINIO_ENDPOINT=http://localhost:9000`).

3. **Зависимости:**
   ```bash
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```

4. **Запуск ETL:** откройте `notebooks/etl.ipynb`, выполните все ячейки (`Run -> Run All`).

5. **Проверка в БД:**
   ```sql
   SELECT COUNT(*) FROM stg.cbr_rates;
   SELECT * FROM stg.cbr_rates WHERE currency_code IN ('USD', 'EUR');
   ```

---

## Проверка идемпотентности
Повторная загрузка того же входа не увеличивает число строк:

```sql
ON CONFLICT (record_date, currency_code) DO NOTHING
```

---

## Результат выполнения
| record_date | currency_code | currency_name | value |
|---|---|---|---|
| 2026-11-24 | EUR | Евро | 90.2815 |
| 2026-11-24 | USD | Доллар США | 82.1488 |

## Next Steps
- **Оркестрация** → ДЗ2 (`hw_2/`, Airflow).
- **Качество данных** → ДЗ2/ДЗ3 (dbt tests).
- **Аналитика** → ДЗ3 (`hw_3/`, Superset).

---

# ДЗ2: оркестрация пайплайна в Apache Airflow + dbt + SCD2

**Ссылка на ДЗ1:** [github.com/aldarovav/DE-HW1](https://github.com/aldarovav/DE-HW1) (корень репозитория). Источник ЦБ РФ сохранен, добавлены Airflow, dbt и SCD2.

## Слои
| Слой | Где | Таблица | Назначение | Ключ | Гранулярность | Обновление |
|---|---|---|---|---|---|---|
| raw | MinIO `landing-zone/cbr/` | `YYYY-MM-DD.json` | Сырой ответ API | дата файла | 1 файл = 1 день | append-only |
| stg | Postgres `stg` | `stg.cbr_rates` | Сырые текстовые строки ЦБ | `(snapshot_id, record_date, currency_code)` | 1 строка = валюта/дата | upsert (`DO UPDATE`) |
| ods | Postgres `ods` | `ods.cbr_rates` (dbt, view) | Типизированные курсы | `cbr_rate_key` | 1 строка = валюта/дата | пересоздается из `stg` |
| dds | Postgres `dds` | `dds.cbr_rates_history` (dbt snapshot) | SCD2-история версий | `cbr_rate_key` + `valid_from` | 1 строка = версия | snapshot (`strategy='check'`) |

## Способ загрузки — инкрементальный
- **Ключ:** `(record_date, currency_code)`, в dbt — `cbr_rate_key = record_date:currency_code`.
- **Граница отбора:** `record_date` из ответа API.
- **Хранение прогресса:** `stg.batches.built_at`, `stg.pipeline_state` (owner).
- **Применение изменений:** STG — `ON CONFLICT DO UPDATE`; DDS — dbt snapshot (`check_cols=['row_hash']`), новая версия только при изменении `value`/`nominal`.
- **Удаления:** append-only (ЦБ не удаляет валюты; отсутствие = нет строки).

## DAG `cbr_rates_etl`
`fetch_cbr → load_to_ods → dbt_build → mark_complete` (4 задачи, Airflow 2.11, LocalExecutor).

- `dags/cbr_rates_etl.py` — DAG.
- `scripts/fetch_cbr.py` — ЦБ → MinIO → `stg.cbr_rates`.
- `scripts/mark_complete.py` — заполняет `built_at`, освобождает owner.
- `dbt/models/` — `stg_cbr_rates`, `ods_cbr_rates`, `fct_cbr_rates`, `current_cbr_rates`.
- `dbt/snapshots/cbr_rates_history.sql` — SCD2 snapshot.

## Проверки качества
- `schema.yml`: `unique`/`not_null` на `cbr_rate_key`, `version_key`, `value`.
- `history_no_overlap.sql`: интервалы версий не пересекаются.
- `history_single_current.sql`: не более одной актуальной версии.
- `demo_failure.sql`: учебный флаг (`scripts/demo_failure.py on/off`) → `dbt_build` падает (`FAIL`), DAG → `failed`.
- Evidence: `hw_2/evidence/dq_failure.txt`.

## Повторный запуск (идемпотентность)
- 1-й запуск (`2026-11-21`): `stg=54`, `ods=54`, `dds=54`, `current=54`.
- 2-й (`2026-11-22`): `108`, повтор `2026-11-22`: `108` (без новых версий).
- 3-й (`2026-11-21_v2`, измененный USD): SCD2 закрыл старую версию USD 21-го, создал новую.
- Evidence: `hw_2/evidence/counts_after_repeat.txt`, `repeat_idempotent.txt`, `scd2_usd.txt`.

## Запуск
1. `cd hw_2 && cp .env.example .env`
2. `docker compose up -d --build`
3. Airflow UI: http://localhost:18080 (`admin` / `admin_local_only`).
4. DAG `cbr_rates_etl` → Trigger DAG → `batch_date=2026-11-21` (затем `2026-11-22`, `2026-11-21_v2`).

## Дополнения
- **dbt:** модели + `dbt build` из DAG (`BashOperator`, `/opt/dbt-venv/bin/dbt`).
- **SCD2:** dbt snapshot `target_schema='dds'`, `unique_key='cbr_rate_key'`, `strategy='check'`, `check_cols=['row_hash']`. Демонстрация изменения атрибута — USD 21-е: `83.7995 → 84.5000`, старая версия закрыта, новая актуальна; повтор — без новых версий.

---

# ДЗ3: аналитическая витрина `dm.cbr_daily` + дашборд Superset

**Ссылка на ДЗ2:** [hw_2/README.md](hw_2/README.md). Тот же источник ЦБ РФ, тот же ODS/DDS (`stg.cbr_rates` → `ods.cbr_rates` → `dds.fct_cbr_rates`, SCD2). В ДЗ3 добавлена аналитическая витрина `dm.cbr_daily` и дашборд Superset.

## 1. Проектирование аналитического результата

**Потребитель:** аналитик финансового отдела / трейдер, который следит за курсами валют ЦБ РФ.

**Вопросы:**
1. Как менялся курс USD и EUR к рублю по дням за выбранный период?
2. Какая валюта укрепилась/ослабла сильнее за период (топ-5 по `change_pct`)?
3. Каков средний курс USD за период и его волатильность (min/max/stddev)?

**Гранулярность:** день × валюта (одна строка = одна валюта на одну дату).
**Ключ:** `(record_date, currency_code)` — уникален.
**Измерения:** `record_date`, `currency_code`, `currency_name`.
**Показатели:**
- `value` — курс валюты к рублю (за `nominal` единиц, как публикует ЦБ);
- `prev_value` — курс в предыдущий доступный день (`LAG`);
- `change_abs` — абсолютное изменение, ₽;
- `change_pct` — изменение, %;
- `is_period_max` — флаг «максимум за период»;
- `volatility_30d` — `STDDEV` за 30 дней.

**Фильтры:** `is_current = true` (актуальная версия SCD2), `value > 0`, `nominal > 0`.

**Правила расчета:** `value` из `dds.fct_cbr_rates` (актуальная версия); `prev_value` `LAG` по `currency_code`; `change_pct` `ROUND(100*(value-prev)/prev, 2)`; `is_period_max` `value = MAX(value) OVER (PARTITION BY currency_code)`; `volatility_30d`  `STDDEV` за 30 предшествующих строк.

**Физическая реализация:** `dm.cbr_daily` — **table, incremental** (`unique_key=['record_date','currency_code']`, `delete+insert`). BI делает много запросов с фильтрами; view поверх SCD2 был бы медленным. Инкремент пересчитывает только `max(record_date) - 3 day` (окно для пересчетов ЦБ). Полный пересчет — `dbt build --full-refresh`.

**Обновление:** `fetch_cbr.py <date>` → `dbt build` (snapshot + `cbr_daily`).

**Схема пути данных:** `stg.cbr_rates` → `ods.cbr_rates` → `dds.fct_cbr_rates` (SCD2) → **`dm.cbr_daily`** (витрина) → Superset dataset `dm.cbr_daily` → дашборд `/superset/dashboard/hw3-cbr/`.

---

## 2. Работающая витрина

**Код:**
- `dbt/models/stg/stg_cbr_rates.sql` — типизация, `row_hash`.
- `dbt/models/ods/ods_cbr_rates.sql` — ODS.
- `dbt/snapshots/cbr_rates_history.sql` — SCD2.
- `dbt/models/dds/fct_cbr_rates.sql` — SCD2-история.
- `dbt/models/dm/cbr_daily.sql` — витрина.
- `dbt/tests/reconcile_rates.sql` — сверка `SUM(value/nominal)` с `dds`.

**Команды построения:**
```bash
docker compose run --rm tools dbt build
```

**Строки и ключи (evidence):** `evidence/cbr_daily_keys.txt` (162 / 162), `evidence/cbr_daily_usd_eur.txt`, `evidence/cbr_daily_full.txt` (235 дней, 54 валюты).

**Повтор:** `evidence/incremental_before_keys.txt` (162/162), `evidence/incremental_after_keys.txt` (162/162) — без дублей.

**Обновление:** `dbt build` полный или инкремент (`dbt build --select cbr_daily`).

---

## 3. Базовый дашборд Superset

**Подключение:** Superset (BI) → `dm.cbr_daily`. URL: http://localhost:13000/superset/dashboard/hw3-cbr/ (логин `teacher` / `Course_demo_2026!`).

**Карточки (5):**
1. **Средний курс USD за период, ₽** — KPI.
2. **Максимальный курс USD, ₽** — KPI.
3. **Минимальный курс USD, ₽** — KPI.
4. **Курс USD по дням** — динамика (line).
5. **Топ-5 валют по изменению за день, %** — сравнение (bar).
6. **Топ-5 валют по волатильности 30д** — сравнение (bar).

**Фильтр:** «Валюта» (`currency_code`), default `USD`. Применяется к KPI и «Курс USD по дням», не применяется к «Топ-5» (сравнение всех валют). Проверка: при `USD` KPI `avg=84.1498, max=84.5, min=83.7995` (совпадает с `evidence/bi_check_usd.txt`).

**Единицы измерения:** ₽ для курса, % для `change_pct`.

**Расчет метрик:** `avg_value = AVG(value)`, `max_value = MAX(value)`, `min_value = MIN(value)`, `max_change_pct = MAX(change_pct)` — по фильтру «Валюта».

**Скриншоты:** `evidence/dashboard.png` (общий вид), `evidence/dashboard_filter_usd.png` (фильтр USD).

---

## 4. Корректность и воспроизводимость

**Проверки структуры и показателя:**
- `dbt test` (schema.yml + tests): `unique`/`not_null` на `cbr_rate_key`, `record_date`, `value`; `reconcile_rates` — сверка `SUM(value/nominal)` витрины с `dds.fct_cbr_rates`; `nonnegative_metrics` — `value > 0`, `change_pct > -100`.
- Намеренное нарушение: `INSERT` дубля в `dm.cbr_daily` → `reconcile_rates` **FAIL** (`evidence/dq_failure.txt`). Восстановление: `dbt build --full-refresh`.

**Сверка BI с SQL:** фильтр «Валюта» = USD → `evidence/bi_check_usd.txt` (`avg=84.1498, max=84.5, min=83.7995`) — совпадает с KPI дашборда.

**Повтор:** `evidence/incremental_before_keys.txt` (162/162) и `evidence/incremental_after_keys.txt` (162/162) — повтор не искажает итог.

**Запуск после клонирования:**
```bash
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
```
- Superset: http://localhost:13000 (`teacher` / `Course_demo_2026!`).
- DBeaver: `localhost:15432`, `marketing`, `de_user` / `de_password`.

**Секреты:** `.env` не публикуется `.gitignore`; вход — `.env.example`. Пользователь Superset `teacher` — учебный.

---

## Evidence (ДЗ3)
`hw_3/evidence/`: `cbr_daily_keys.txt`, `cbr_daily_usd_eur.txt`, `cbr_daily_full.txt`, `bi_check_usd.txt`, `dq_failure.txt`, `incremental_before_keys.txt`, `incremental_23.txt`, `incremental_after_keys.txt`, `dashboard.png`, `dashboard_filter_usd.png`.