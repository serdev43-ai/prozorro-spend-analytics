-- Grain: one row per (tender_id, bid_id, lot_key). Bids on multi-lot tenders carry lotValues;
-- bids on tenders without lots get lot_key '__tender__'.
with bids as (
    select * from {{ ref('stg_prozorro__bids') }}
),

lot_bids as (
    select
        b.tender_id,
        b.bid_id,
        {{ json_value('lv', '$.relatedLot') }} as lot_key,
        coalesce({{ json_value('lv', '$.status') }}, b.bid_status) as bid_status,
        {{ money(json_value('lv', '$.value.amount')) }} as value_amount,
        upper({{ json_value('lv', '$.value.currency') }}) as value_currency
    from bids as b
    {{ json_array_elements('b.lot_values_json', 'lv') }}
),

tender_bids as (
    select
        tender_id,
        bid_id,
        '__tender__' as lot_key,
        bid_status,
        value_amount,
        value_currency
    from bids
    where lot_values_json is null or lot_values_json in ('[]', 'null')
)

select * from lot_bids
union all
select * from tender_bids
