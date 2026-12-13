-- Grain: one row per (tender_id, lot_id).
select
    t.tender_id,
    {{ json_value('lot', '$.id') }} as lot_id,
    {{ json_value('lot', '$.title') }} as lot_title,
    {{ json_value('lot', '$.status') }} as lot_status,
    {{ money(json_value('lot', '$.value.amount')) }} as value_amount,
    upper({{ json_value('lot', '$.value.currency') }}) as value_currency,
    {{ to_utc_ts(json_value('lot', '$.date')) }} as lot_date
from {{ ref('stg_prozorro__tenders') }} as t
{{ json_array_elements('t.lots_json', 'lot') }}
