{% macro generate_schema_name(custom_schema_name, node) -%}
  {{ custom_schema_name if custom_schema_name else target.schema }}
{%- endmacro %}
-- В личном учебном стенде используем ods/dds/dm буквально.
-- В общей БД нужен префикс окружения/разработчика для изоляции схем.
