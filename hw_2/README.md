# ДЗ2. Airflow + dbt + SCD2 для курсов ЦБ РФ

Продолжение [ДЗ1](https://github.com/aldarovav/DE-HW1). Источник REST API ЦБ РФ сохранён из ДЗ1. 
Добавлены: Apache Airflow, dbt модели + snapshot SCD2, инкрементальная загрузка.

## Слои

| Слой | Где | Таблица/файл | Назначение | Ключ | Гранулярность | Обновление |
|---|---|---|---|---|---|---|
| raw | MinIO `landing-zone/cbr/` | `YYYY-MM-DD.json` | Сырой ответ API | дата файла | 1 файл = 1 день | append-only |
| stg | Postgres `stg` | `stg.cbr_rates` | Сырые текстовые строки ЦБ | `(snapshot_id, record_date, currency_code)` | 1 строка = валюта/дата | upsert (`DO UPDATE`) |
| ods | Postgres `ods` | `ods.cbr_rates` (dbt, table) | Типизированные курсы | `cbr_rate_key` | 1 строка = валюта/дата | пересоздаётся из `stg` |
| dds | Postgres `dds` | `dds.cbr_rates_history` (dbt snapshot) | SCD2-история версий | `cbr_rate_key` + `valid_from` | 1 строка = версия | snapshot (`strategy='check'`) |

Схема движения: `REST API → MinIO (raw) → stg → ods → dds (snapshot)`.

## Способ загрузки инкрементальный

- **Ключ:** `(record_date, currency_code)`, в dbt `cbr_rate_key = record_date:currency_code`.
- **Граница отбора:** `record_date` из ответа API.
- **Хранение прогресса:** `stg.batches.built_at`, `stg.pipeline_state` (owner).
- **Применение изменений:**
  - STG: `INSERT ... ON CONFLICT (snapshot_id, record_date, currency_code) DO UPDATE`
    (повторный пакет не создаёт дублей, обновляет `value`/`nominal`).
  - DDS: dbt snapshot `strategy='check'`, `check_cols=['row_hash']` — новая версия
    только при изменении `value`/`nominal`, `valid_to` заполняется у старой.
- **Опоздавшие записи:** ЦБ отдаёт срез на дату; пересчёт возможен только для текущей даты, обрабатывается `DO UPDATE` + snapshot.
- **Удаления:** append-only ЦБ не удаляет валюты; отсутствие = нет строки.

## Запуск

1. `cp hw_2/.env.example hw_2/.env`.
2. `docker compose -f hw_2/docker-compose.yml up -d --build`.
3. Airflow UI: http://localhost:18080 (`admin` / `admin_local_only`).
4. DAG `cbr_rates_etl` → **Trigger DAG** → `batch_date` = `2026-11-21` затем `2026-11-22`.

## Чтение результата

- raw: MinIO Console http://localhost:19001 → `landing-zone/cbr/`.
- stg: `SELECT * FROM stg.cbr_rates WHERE record_date='2026-11-21';`
- ods: `SELECT * FROM ods.cbr_rates WHERE record_date='2026-11-21';`
- dds: `SELECT * FROM dds.fct_cbr_rates WHERE currency_code='USD' ORDER BY record_date;`
- проверки: `hw_2/sql/checks.sql` через `tools`.

## Проверки качества

- `schema.yml`: `unique`/`not_null` на `cbr_rate_key`, `version_key`, `value`.
- `history_no_overlap.sql`: интервалы версий не пересекаются.
- `history_single_current.sql`: не более одной актуальной версии.
- `demo_failure.sql`: учебный флаг `scripts/demo_failure.py on/off`, при `on` `dbt_build` падает (`FAIL`), DAG → `failed`. Evidence: `evidence/dq_failure.txt`.

## Идемпотентность повторного запуска

- 1-й запуск `2026-11-21`: `stg=54`, `ods=54`, `dds=54`, `current=54`.
- 2-й запуск `2026-11-22`: `stg=108`, `ods=108`, `dds=108`, `current=108`.
- Повтор `2026-11-22`: `108` без новых версий. Evidence: `evidence/counts_after_repeat.txt`,
  `evidence/repeat_idempotent.txt`, `evidence/scd2_usd.txt`.

## Дополнения

- **dbt:** модели `stg_cbr_rates` view, `ods_cbr_rates` table, `fct_cbr_rates` view,
  `current_cbr_rates` view, snapshot `cbr_rates_history`. Зависимости `source`/`ref`.
  Запуск: `dbt build` из DAG `BashOperator`, `/opt/dbt-venv/bin/dbt`.
- **SCD2:** dbt snapshot `target_schema='dds'`, `unique_key='cbr_rate_key'`,
  `strategy='check'`, `check_cols=['row_hash']`, `invalidate_hard_deletes=true`.
  Демонстрация: USD 21.11 `83.7995` и 22.11 `84.5000` две версии и обе актуальны, разные `cbr_rate_key`; повтор 22.11 без новых версий.

## Evidence

- `evidence/counts.txt`, `evidence/counts_after_repeat.txt` — COUNT по слоям.
- `evidence/scd2_usd.txt`  SCD2 USD 21.11 и 22.11
- `evidence/repeat_idempotent.txt`  повтор не создал версий.
- `evidence/dq_failure.txt` `demo_failure` → `dbt_build` FAILED.

## Изменение атрибута (SCD2)

Третий пакет `batch_date=2026-11-21_v2` `sample_data/cbr_2026-11-21_v2.json` с той же датой `record_date=2026-11-21`, но `USD.Value=84.5000`, а было `83.7995`. 
Snapshot `strategy='check'` обнаружил изменение `row_hash` и:
- закрыл старую версию USD 21.11 `valid_to` заполнен, `is_current=false`;
- создал новую версию `valid_from=now`, `is_current=true`.

Evidence: `evidence/scd2_usd.txt` две версии USD 21.11.

Повтор `2026-11-21_v2`: новых версий не создано `total_versions=109`, `current=108`.
Evidence: `evidence/repeat_idempotent.txt`.
