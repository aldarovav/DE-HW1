-- Владелец незавершённой обработки. Строка переживает перезапуск контейнеров.
create table stg.pipeline_state (
 singleton boolean primary key check(singleton),
 snapshot_id text references stg.batches, owner text, started_at timestamptz
);
insert into stg.pipeline_state(singleton) values(true);
-- Флаг отдельной учебной ошибки dbt. Исходный календарь не повреждаем.
create table stg.demo_control(singleton boolean primary key check(singleton), fail_dbt_check boolean not null default false);
insert into stg.demo_control(singleton) values(true);
