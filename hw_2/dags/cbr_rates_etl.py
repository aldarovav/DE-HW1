"""Три явных шага: принимаем батч ЦБ, выполняем dbt build, отмечаем успех."""
from datetime import timedelta

import pendulum
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator

with DAG(
    dag_id='cbr_rates_etl',
    start_date=pendulum.datetime(2026, 11, 1, tz='UTC'),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={'retries': 0, 'execution_timeout': timedelta(minutes=10)},
    params={'batch_date': Param('2026-11-21', type='string')},
    tags=['hw2', 'dbt', 'SCD2'],
    doc_md='ЦБ РФ → MinIO → stg.cbr_rates → dbt build (ODS + SCD2 snapshot) → mark_complete',
) as dag:
    task_env = {'BATCH_DATE': '{{ params.batch_date }}', 'RUN_ID': '{{ run_id }}'}

    fetch_cbr = BashOperator(
        task_id='fetch_cbr',
        bash_command='/opt/dbt-venv/bin/python /app/scripts/fetch_cbr.py "$BATCH_DATE" --run-id "$RUN_ID"',
        env=task_env,
        append_env=True,
        skip_on_exit_code=None,
    )
    dbt_build = BashOperator(
        task_id='dbt_build',
        bash_command='/opt/dbt-venv/bin/dbt build --project-dir /app/dbt --profiles-dir /app/dbt',
        env=task_env,
        append_env=True,
        skip_on_exit_code=None,
    )
    mark_complete = BashOperator(
        task_id='mark_complete',
        bash_command='/opt/dbt-venv/bin/python /app/scripts/mark_complete.py "$BATCH_DATE" --run-id "$RUN_ID"',
        env=task_env,
        append_env=True,
        skip_on_exit_code=None,
    )

    fetch_cbr >> dbt_build >> mark_complete
