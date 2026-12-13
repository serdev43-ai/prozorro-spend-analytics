-- Reconciliation: every raw tender version reaches staging, and every tender has exactly one latest
-- row. Returns a row per mismatching measure (error).
with raw_counts as (
    select
        count(*) as n_versions,
        count(distinct tender_id) as n_tenders
    from {{ source('raw', 'prozorro_tenders') }}
),

stg_counts as (
    select
        (select count(*) from {{ ref('stg_prozorro__tender_versions') }}) as n_versions,
        (select count(*) from {{ ref('stg_prozorro__tenders') }}) as n_tenders
)

select
    'versions' as measure,
    r.n_versions as raw_value,
    s.n_versions as stg_value
from raw_counts as r cross join stg_counts as s
where r.n_versions != s.n_versions
union all
select
    'tenders' as measure,
    r.n_tenders as raw_value,
    s.n_tenders as stg_value
from raw_counts as r cross join stg_counts as s
where r.n_tenders != s.n_tenders
