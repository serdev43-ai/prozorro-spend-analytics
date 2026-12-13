{#- ADR-006: JSON helpers with DuckDB and BigQuery implementations.
    Child arrays are stored as JSON strings in raw (items_json, awards_json, ...). -#}

{# Scalar at a JSONPath, as string. #}
{% macro json_value(col, path) -%}
    {{ return(adapter.dispatch('json_value')(col, path)) }}
{%- endmacro %}
{% macro default__json_value(col, path) -%}json_extract_string({{ col }}, '{{ path }}'){%- endmacro %}
{% macro bigquery__json_value(col, path) -%}json_value({{ col }}, '{{ path }}'){%- endmacro %}

{# JSON fragment (object/array) at a JSONPath, as JSON text. #}
{% macro json_query(col, path) -%}
    {{ return(adapter.dispatch('json_query')(col, path)) }}
{%- endmacro %}
{% macro default__json_query(col, path) -%}cast(json_extract({{ col }}, '{{ path }}') as varchar){%- endmacro %}
{% macro bigquery__json_query(col, path) -%}json_query({{ col }}, '{{ path }}'){%- endmacro %}

{# FROM-clause fragment: one row per element of the JSON array in `col` (at `path`).
   Usage: from t {{ json_array_elements('t.items_json', 'item') }}  -> column `item` (JSON text) #}
{% macro json_array_elements(col, alias, path='$') -%}
    {{ return(adapter.dispatch('json_array_elements')(col, alias, path)) }}
{%- endmacro %}
{% macro default__json_array_elements(col, alias, path) -%}
    cross join unnest(cast(json_extract({{ col }}, '{{ path }}[*]') as varchar[])) as {{ alias }}_u({{ alias }})
{%- endmacro %}
{% macro bigquery__json_array_elements(col, alias, path) -%}
    cross join unnest(json_query_array({{ col }}, '{{ path }}')) as {{ alias }}
{%- endmacro %}
