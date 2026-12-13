-- Grain: one row per tender version (tender_id, date_modified).
-- Exact duplicates of a version (re-fetched) keep the latest ingestion; test tenders are dropped.
with source as (
    select * from {{ source('raw', 'prozorro_tenders') }}
    where not coalesce(is_test, false)
)

select
    tender_id,
    tender_public_id,
    date_modified,
    modified_date,
    date_created,
    tender_date,
    status,
    procurement_method,
    procurement_method_type,
    main_procurement_category,
    value_amount,
    upper(value_currency) as value_currency,
    value_vat_included,
    buyer_scheme,
    buyer_id,
    trim(buyer_name) as buyer_name,
    buyer_kind,
    nullif(trim(buyer_region), '') as buyer_region,
    nullif(trim(buyer_locality), '') as buyer_locality,
    tender_period_start,
    tender_period_end,
    number_of_bids,
    items_json,
    lots_json,
    bids_json,
    awards_json,
    contracts_json,
    cancellations_json,
    _ingested_at,
    _run_id
from source
where true
qualify row_number() over (
    partition by tender_id, date_modified order by _ingested_at desc
) = 1
