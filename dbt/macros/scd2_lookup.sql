{#- As-of join to an SCD2 dimension: event_ts in [valid_from, valid_to). -#}
{% macro scd2_join(dim, alias, natural_key_col, fact_key_expr, event_ts_expr) -%}
    left join {{ dim }} as {{ alias }}
        on {{ fact_key_expr }} = {{ alias }}.{{ natural_key_col }}
        and {{ event_ts_expr }} >= {{ alias }}.valid_from
        and ({{ event_ts_expr }} < {{ alias }}.valid_to or {{ alias }}.valid_to is null)
{%- endmacro %}
