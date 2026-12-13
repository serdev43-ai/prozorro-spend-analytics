-- Grain: one row per (buyer_key, valid_from): a change of tracked buyer attributes.
-- Built from ALL tender versions ordered by date_modified; consecutive identical states collapse
-- (hash vs lag(hash)). This is the BigQuery-safe SCD2 (no MERGE/snapshot), see ADR-003.
-- The first observed state is assumed valid since 1900-01-01: we cannot know earlier attributes,
-- and as-of lookups for old tenders must still resolve.
with observed as (
    select
        {{ party_key('buyer_scheme', 'buyer_id') }} as buyer_key,
        buyer_scheme,
        {{ party_name('buyer_scheme', 'buyer_id', 'buyer_name') }} as buyer_name,
        buyer_kind,
        buyer_region,
        buyer_locality,
        date_modified as observed_at,
        tender_id,
        {{ hash_key(['buyer_name', 'buyer_kind', 'buyer_region', 'buyer_locality']) }} as attr_hash
    from {{ ref('stg_prozorro__tender_versions') }}
    where buyer_id is not null
),

ordered as (
    select
        *,
        lag(attr_hash) over (partition by buyer_key order by observed_at, tender_id) as prev_hash,
        row_number() over (partition by buyer_key order by observed_at, tender_id) as seq
    from observed
)

select
    buyer_key,
    buyer_scheme,
    buyer_name,
    buyer_kind,
    buyer_region,
    buyer_locality,
    attr_hash,
    observed_at as first_observed_at,
    case when seq = 1 then {{ to_utc_ts("'1900-01-01T00:00:00+00:00'") }} else observed_at end as valid_from
from ordered
where prev_hash is null or prev_hash != attr_hash
