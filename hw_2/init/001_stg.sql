create schema if not exists stg;
create table stg.batches (
    snapshot_id text primary key,
    as_of timestamptz not null,
    manifest_sha256 text not null,
    loaded_at timestamptz not null default clock_timestamp(),
    built_at timestamptz
);
create table stg.current_batch (
    singleton boolean primary key check(singleton),
    snapshot_id text references stg.batches
);
create table stg.cbr_rates (
    snapshot_id text references stg.batches,
    record_date text,
    currency_code text,
    currency_name text,
    nominal text,
    value text,
    primary key (snapshot_id, record_date, currency_code)
);
