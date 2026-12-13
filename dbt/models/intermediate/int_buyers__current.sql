-- Grain: one row per buyer_key: attributes from the most recent tender version. Source of the
-- DuckDB snapshot `snap_buyers` (the snapshot must see the same current state as dim_buyer).
select
    buyer_key,
    buyer_name,
    buyer_kind,
    buyer_region,
    buyer_locality,
    attr_hash
from {{ ref('int_buyers__versions') }}
where true
qualify row_number() over (partition by buyer_key order by first_observed_at desc) = 1
