-- Grain: one row per (tender_id, bid_id, tenderer_key). Raw identifiers: staging is not exposed.
select
    b.tender_id,
    b.bid_id,
    {{ json_value('tr', '$.identifier.scheme') }} as tenderer_scheme,
    {{ json_value('tr', '$.identifier.id') }} as tenderer_id,
    {{ party_key(json_value('tr', '$.identifier.scheme'), json_value('tr', '$.identifier.id')) }} as tenderer_key,
    {{ json_value('tr', '$.name') }} as tenderer_name
from {{ ref('stg_prozorro__bids') }} as b
{{ json_array_elements('b.tenderers_json', 'tr') }}
