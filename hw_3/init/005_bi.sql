do $$ begin
  if not exists (select 1 from pg_roles where rolname = 'bi_reader') then
    create role bi_reader login password 'bi_password';
  end if;
end $$;
grant usage on schema dm to bi_reader;
grant select on all tables in schema dm to bi_reader;
alter default privileges in schema dm grant select on tables to bi_reader;
