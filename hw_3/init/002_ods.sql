-- ODS: типизация текущего пакета ЦБ + стабильный ключ + row_hash для SCD2.
create schema if not exists ods;
create table ods.cbr_rates (
    snapshot_id text,
    record_date date,
    currency_code text,
    currency_name text,
    nominal integer,
    value numeric(10,4),
    cbr_rate_key text,
    row_hash text,
    primary key (record_date, currency_code)
);
