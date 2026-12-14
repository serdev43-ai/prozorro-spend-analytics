{#- Portable types and conversions. -#}

{% macro type_money() -%}
    {{ return(adapter.dispatch('type_money')()) }}
{%- endmacro %}
{% macro default__type_money() -%}decimal(20, 2){%- endmacro %}
{% macro bigquery__type_money() -%}numeric{%- endmacro %}

{% macro money(expr) -%}cast({{ expr }} as {{ type_money() }}){%- endmacro %}

{# ISO-8601 string with offset -> UTC timestamp #}
{% macro to_utc_ts(expr) -%}
    {{ return(adapter.dispatch('to_utc_ts')(expr)) }}
{%- endmacro %}
{% macro default__to_utc_ts(expr) -%}cast({{ expr }} as timestamptz){%- endmacro %}
{% macro bigquery__to_utc_ts(expr) -%}timestamp({{ expr }}){%- endmacro %}

{# Calendar date of a UTC timestamp (DuckDB session TimeZone is pinned to UTC in profiles.yml) #}
{% macro ts_date(expr) -%}
    {{ return(adapter.dispatch('ts_date')(expr)) }}
{%- endmacro %}
{% macro default__ts_date(expr) -%}cast({{ expr }} as date){%- endmacro %}
{% macro bigquery__ts_date(expr) -%}date({{ expr }}){%- endmacro %}

{# yyyymmdd integer key #}
{% macro date_key(date_expr) -%}
    cast(extract(year from {{ date_expr }}) * 10000 + extract(month from {{ date_expr }}) * 100 + extract(day from {{ date_expr }}) as {{ dbt.type_int() }})
{%- endmacro %}

{# yyyymm integer #}
{% macro year_month(date_expr) -%}
    cast(extract(year from {{ date_expr }}) * 100 + extract(month from {{ date_expr }}) as {{ dbt.type_int() }})
{%- endmacro %}

{% macro sha256_hex(expr) -%}
    {{ return(adapter.dispatch('sha256_hex')(expr)) }}
{%- endmacro %}
{% macro default__sha256_hex(expr) -%}sha256({{ expr }}){%- endmacro %}
{% macro bigquery__sha256_hex(expr) -%}to_hex(sha256({{ expr }})){%- endmacro %}

{% macro regexp_full_match(expr, pattern) -%}
    {{ return(adapter.dispatch('regexp_full_match')(expr, pattern)) }}
{%- endmacro %}
{% macro default__regexp_full_match(expr, pattern) -%}regexp_full_match({{ expr }}, '{{ pattern }}'){%- endmacro %}
{% macro bigquery__regexp_full_match(expr, pattern) -%}regexp_contains({{ expr }}, r'^{{ pattern }}$'){%- endmacro %}

{# Replace every match (DuckDB replaces only the first one without the 'g' flag) #}
{% macro regexp_replace_all(expr, pattern, repl) -%}
    {{ return(adapter.dispatch('regexp_replace_all')(expr, pattern, repl)) }}
{%- endmacro %}
{% macro default__regexp_replace_all(expr, pattern, repl) -%}regexp_replace({{ expr }}, '{{ pattern }}', '{{ repl }}', 'g'){%- endmacro %}
{% macro bigquery__regexp_replace_all(expr, pattern, repl) -%}regexp_replace({{ expr }}, r'{{ pattern }}', '{{ repl }}'){%- endmacro %}

{# 64-bit float on both engines (dbt.type_float() is 32-bit FLOAT on DuckDB) #}
{% macro type_double() -%}
    {{ return(adapter.dispatch('type_double')()) }}
{%- endmacro %}
{% macro default__type_double() -%}double{%- endmacro %}
{% macro bigquery__type_double() -%}float64{%- endmacro %}
