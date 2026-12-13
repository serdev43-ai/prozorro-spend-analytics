-- Grain: one row per buyer attribute version (SCD2). buyer_sk = hash(buyer_key, valid_from).
-- valid_to is exclusive and null for the current row. '-1' is the unknown member for orphan FKs.
with versions as (
    select * from {{ ref('int_buyers__versions') }}
),

scd as (
    select
        {{ hash_key(['buyer_key', 'valid_from']) }} as buyer_sk,
        buyer_key,
        buyer_scheme,
        buyer_name,
        buyer_kind,
        buyer_region,
        buyer_locality,
        attr_hash,
        valid_from,
        lead(valid_from) over (partition by buyer_key order by valid_from) as valid_to,
        first_observed_at
    from versions
)

select
    s.buyer_sk,
    s.buyer_key,
    s.buyer_scheme,
    s.buyer_name,
    s.buyer_kind,
    s.buyer_region,
    coalesce(ra.region_code, 'UNKNOWN') as region_code,
    s.buyer_locality,
    s.attr_hash,
    s.valid_from,
    s.valid_to,
    s.valid_to is null as is_current,
    s.first_observed_at
from scd as s
left join {{ ref('region_aliases') }} as ra
    on lower(trim(s.buyer_region)) = ra.alias_normalised

union all

select
    '-1', 'UNKNOWN', null, 'Unknown buyer', null, null, 'UNKNOWN', null, null,
    {{ to_utc_ts("'1900-01-01T00:00:00+00:00'") }}, null, true, null
