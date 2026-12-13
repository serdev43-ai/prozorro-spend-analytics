-- Grain: one row per (tender_id, bid_id). Bids are published only after the auction.
select
    t.tender_id,
    {{ json_value('bid', '$.id') }} as bid_id,
    {{ json_value('bid', '$.status') }} as bid_status,
    {{ to_utc_ts(json_value('bid', '$.date')) }} as bid_date,
    {{ money(json_value('bid', '$.value.amount')) }} as value_amount,
    upper({{ json_value('bid', '$.value.currency') }}) as value_currency,
    {{ json_query('bid', '$.lotValues') }} as lot_values_json,
    {{ json_query('bid', '$.tenderers') }} as tenderers_json
from {{ ref('stg_prozorro__tenders') }} as t
{{ json_array_elements('t.bids_json', 'bid') }}
