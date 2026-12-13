-- Grain: one row per (tender_id, item_id) of the latest tender version.
select
    t.tender_id,
    {{ json_value('item', '$.id') }} as item_id,
    {{ json_value('item', '$.classification.scheme') }} as classification_scheme,
    {{ json_value('item', '$.classification.id') }} as cpv_code,
    {{ json_value('item', '$.classification.description') }} as cpv_description,
    cast({{ json_value('item', '$.quantity') }} as {{ type_double() }}) as quantity,
    {{ json_value('item', '$.unit.code') }} as unit_code,
    {{ json_value('item', '$.unit.name') }} as unit_name,
    {{ json_value('item', '$.relatedLot') }} as lot_id,
    t.date_modified
from {{ ref('stg_prozorro__tenders') }} as t
{{ json_array_elements('t.items_json', 'item') }}
