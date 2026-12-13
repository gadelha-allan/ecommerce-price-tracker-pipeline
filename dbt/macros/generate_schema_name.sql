{#
  Usa o +schema de cada camada como nome final do schema (staging,
  intermediate, marts), em vez do padrão do dbt, que concatena com o schema
  do profile (analytics_staging, ...).
#}
{% macro generate_schema_name(custom_schema_name, node) -%}
    {%- if custom_schema_name is none -%}
        {{ target.schema }}
    {%- else -%}
        {{ custom_schema_name | trim }}
    {%- endif -%}
{%- endmacro %}
