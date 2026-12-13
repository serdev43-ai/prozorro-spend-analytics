-- Grain: one row per (tender_id, award_id).
select
    t.tender_id,
    {{ json_value('aw', '$.id') }} as award_id,
    {{ json_value('aw', '$.status') }} as award_status,
    {{ to_utc_ts(json_value('aw', '$.date')) }} as award_date,
    coalesce({{ json_value('aw', '$.lotID') }}, {{ json_value('aw', '$.lot_id') }}) as lot_id,
    {{ json_value('aw', '$.bid_id') }} as bid_id,
    {{ money(json_value('aw', '$.value.amount')) }} as value_amount,
    upper({{ json_value('aw', '$.value.currency') }}) as value_currency,
    {{ json_query('aw', '$.suppliers') }} as suppliers_json
from {{ ref('stg_prozorro__tenders') }} as t
{{ json_array_elements('t.awards_json', 'aw') }}
