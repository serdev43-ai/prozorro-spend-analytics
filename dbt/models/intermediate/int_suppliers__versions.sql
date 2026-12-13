-- Grain: one row per (supplier_key, valid_from). Same pattern as int_buyers__versions, observed
-- from award suppliers in ALL tender versions. Individuals are already pseudonymised (party_key).
with versions as (
    select
        tender_id,
        date_modified,
        awards_json
    from {{ ref('stg_prozorro__tender_versions') }}
),

awards as (
    select
        v.tender_id,
        v.date_modified,
        {{ json_query('aw', '$.suppliers') }} as suppliers_json
    from versions as v
    {{ json_array_elements('v.awards_json', 'aw') }}
),

observed as (
    select
        {{ party_key(json_value('sup', '$.identifier.scheme'), json_value('sup', '$.identifier.id')) }} as supplier_key,
        {{ json_value('sup', '$.identifier.scheme') }} as supplier_scheme,
        {{ is_individual(json_value('sup', '$.identifier.scheme'), json_value('sup', '$.identifier.id')) }} as is_individual,
        {{ party_name(json_value('sup', '$.identifier.scheme'), json_value('sup', '$.identifier.id'), json_value('sup', '$.name')) }} as supplier_name,
        {{ json_value('sup', '$.address.region') }} as supplier_region,
        {{ json_value('sup', '$.scale') }} as supplier_scale,
        -- the unnest macro adds a second relation, so the qualifier is needed despite RF03
        a.date_modified as observed_at,  -- noqa: RF03
        a.tender_id
    from awards as a
    {{ json_array_elements('a.suppliers_json', 'sup') }}
),

hashed as (
    select
        *,
        {{ hash_key(['supplier_name', 'supplier_region', 'supplier_scale']) }} as attr_hash
    from observed
    where supplier_key is not null
),

-- the same supplier can appear in several awards of one version: keep one observation
dedup as (
    select * from hashed
    where true
    qualify row_number() over (
        partition by supplier_key, observed_at, tender_id order by attr_hash
    ) = 1
),

ordered as (
    select
        *,
        lag(attr_hash) over (partition by supplier_key order by observed_at, tender_id) as prev_hash,
        row_number() over (partition by supplier_key order by observed_at, tender_id) as seq
    from dedup
)

select
    supplier_key,
    supplier_scheme,
    is_individual,
    supplier_name,
    supplier_region,
    supplier_scale,
    attr_hash,
    observed_at as first_observed_at,
    case when seq = 1 then {{ to_utc_ts("'1900-01-01T00:00:00+00:00'") }} else observed_at end as valid_from
from ordered
where prev_hash is null or prev_hash != attr_hash
