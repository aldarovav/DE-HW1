FROM apache/airflow:2.11.0-python3.11
USER root
# Отдельная среда dbt: его зависимости не меняют зависимости Airflow.
RUN apt-get update && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.lock.txt /tmp/dbt-requirements.lock.txt
RUN python -m venv /opt/dbt-venv \
    && /opt/dbt-venv/bin/python -m pip install --no-cache-dir -r /tmp/dbt-requirements.lock.txt
COPY --chown=airflow:root dbt /app/dbt
COPY --chown=airflow:root scripts /app/scripts
RUN mkdir -p /var/dbt/target /var/dbt/logs && chown -R airflow:root /app /var/dbt
ENV DBT_PROFILES_DIR=/app/dbt DBT_SEND_ANONYMOUS_USAGE_STATS=false PYTHONUNBUFFERED=1
USER airflow
