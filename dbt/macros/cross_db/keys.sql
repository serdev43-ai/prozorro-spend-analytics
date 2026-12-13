{#- Surrogate keys and privacy helpers. -#}

{# md5 over a null-safe, separator-joined list of columns #}
{% macro hash_key(cols) -%}
    {{ dbt_utils.generate_surrogate_key(cols) }}
{%- endmacro %}

{# Individual entrepreneurs (ФОП) are identified by a 10-digit RNOKPP under UA-EDR;
   legal entities by an 8-digit EDRPOU. #}
{% macro is_individual(scheme, id) -%}
    coalesce({{ scheme }} = 'UA-EDR' and {{ regexp_full_match(id, '[0-9]{10}') }}, false)
{%- endmacro %}

{# Natural key of a party. Individuals are pseudonymised with a salted SHA-256 (docs/privacy.md):
   the real RNOKPP never reaches intermediate or marts. #}
{% macro party_key(scheme, id) -%}
    case
        when {{ is_individual(scheme, id) }}
            then 'IND:' || substr({{ sha256_hex("'" ~ env_var('PII_SALT', 'dev-salt-change-me') ~ "' || " ~ id) }}, 1, 16)
        else coalesce({{ scheme }}, 'UNKNOWN') || ':' || coalesce({{ id }}, 'UNKNOWN')
    end
{%- endmacro %}

{% macro party_name(scheme, id, name) -%}
    case
        when {{ is_individual(scheme, id) }}
            then 'Individual entrepreneur #' || substr({{ sha256_hex("'" ~ env_var('PII_SALT', 'dev-salt-change-me') ~ "' || " ~ id) }}, 1, 8)
        else {{ name }}
    end
{%- endmacro %}
