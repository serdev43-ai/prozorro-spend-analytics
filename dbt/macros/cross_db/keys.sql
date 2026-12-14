{#- Surrogate keys and privacy helpers. -#}

{# md5 over a null-safe, separator-joined list of columns #}
{% macro hash_key(cols) -%}
    {{ dbt_utils.generate_surrogate_key(cols) }}
{%- endmacro %}

{# Identifiers as published carry spaces, tabs, backticks and mixed case (seen in the 2026-11/12
   backfill), so they are normalised to upper-case letters and digits before any rule applies. #}
{% macro party_id_norm(id) -%}
    {{ regexp_replace_all('upper(' ~ id ~ ')', '[^0-9A-ZА-ЯІЇЄҐ]', '') }}
{%- endmacro %}

{% macro party_scheme_norm(scheme) -%}
    upper(trim({{ scheme }}))
{%- endmacro %}

{# Under UA-EDR only an EDRPOU (legal entity: 8 digits, sometimes published without leading zeros)
   is public. Everything else there is a person: a 10-digit RNOKPP, a passport number (2 letters +
   6 digits), an ID-card number or a mistyped id. A 10-digit id is treated as an RNOKPP under any
   scheme (real data has them under UA-FIN), even if that hides a foreign register number.
   When in doubt, pseudonymise (docs/privacy.md). #}
{% macro is_individual(scheme, id) -%}
    coalesce(
        {{ party_id_norm(id) }} != ''
        and (
            ({{ party_scheme_norm(scheme) }} = 'UA-EDR'
                and not {{ regexp_full_match(party_id_norm(id), '[0-9]{5,8}') }})
            or {{ regexp_full_match(party_id_norm(id), '[0-9]{10}') }}
        ),
        false
    )
{%- endmacro %}

{# The salt for pseudonyms. Dev/CI may fall back to a public placeholder; a prod target must not,
   because a 10-digit id hashed with a known salt is reversible by brute force (docs/privacy.md). #}
{% macro pii_salt() -%}
    {%- set salt = env_var('PII_SALT', '') -%}
    {%- if target.name.startswith('prod') and (salt | length < 32 or salt == 'change-me') -%}
        {{ exceptions.raise_compiler_error("PII_SALT must be a secret of at least 32 characters for target " ~ target.name) }}
    {%- endif -%}
    {{- salt if salt else 'dev-salt-change-me' -}}
{%- endmacro %}

{# Natural key of a party. Individuals are pseudonymised with a salted SHA-256 of the normalised id
   (docs/privacy.md): the real id never reaches intermediate or marts. Legal entities keep a readable
   'UA-EDR:<8 digits>' key. #}
{% macro party_key(scheme, id) -%}
    case
        when {{ is_individual(scheme, id) }}
            then 'IND:' || substr({{ sha256_hex("'" ~ pii_salt() ~ "' || " ~ party_id_norm(id)) }}, 1, 16)
        when {{ party_scheme_norm(scheme) }} = 'UA-EDR' and {{ party_id_norm(id) }} != ''
            then 'UA-EDR:' || lpad({{ party_id_norm(id) }}, 8, '0')
        else coalesce({{ scheme }}, 'UNKNOWN') || ':' || coalesce(nullif(trim({{ id }}), ''), 'UNKNOWN')
    end
{%- endmacro %}

{% macro party_name(scheme, id, name) -%}
    case
        when {{ is_individual(scheme, id) }}
            then 'Individual entrepreneur #' || substr({{ sha256_hex("'" ~ pii_salt() ~ "' || " ~ party_id_norm(id)) }}, 1, 8)
        else {{ name }}
    end
{%- endmacro %}
