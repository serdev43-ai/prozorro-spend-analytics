-- Grain: one row per supplier attribute version (SCD2). Individual entrepreneurs are
-- pseudonymised upstream (supplier_key = 'IND:<salted sha256>', name = 'Individual entrepreneur #...').
with versions as (
    select * from {{ ref('int_suppliers__versions') }}
)

select
    {{ hash_key(['supplier_key', 'valid_from']) }} as supplier_sk,
    supplier_key,
    supplier_scheme,
    is_individual,
    supplier_name,
    supplier_region,
    supplier_scale,
    attr_hash,
    valid_from,
    lead(valid_from) over (partition by supplier_key order by valid_from) as valid_to,
    lead(valid_from) over (partition by supplier_key order by valid_from) is null as is_current,
    first_observed_at
from versions

union all

select
    '-1', 'UNKNOWN', null, false, 'Unknown supplier', null, null, null,
    {{ to_utc_ts("'1900-01-01T00:00:00+00:00'") }}, null, true, null
