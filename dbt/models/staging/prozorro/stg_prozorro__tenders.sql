-- Grain: one row per tender, its latest version. A late update simply wins here.
select *
from {{ ref('stg_prozorro__tender_versions') }}
where true
qualify row_number() over (
    partition by tender_id order by date_modified desc, _ingested_at desc
) = 1
