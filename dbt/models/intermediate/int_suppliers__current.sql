-- Grain: one row per supplier_key (latest observed attributes). Source of snapshot `snap_suppliers`.
select
    supplier_key,
    is_individual,
    supplier_name,
    supplier_region,
    supplier_scale,
    attr_hash
from {{ ref('int_suppliers__versions') }}
where true
qualify row_number() over (partition by supplier_key order by first_observed_at desc) = 1
