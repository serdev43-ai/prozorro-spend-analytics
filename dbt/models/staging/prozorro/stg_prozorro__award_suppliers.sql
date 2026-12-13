-- Grain: one row per (tender_id, award_id, supplier_key). In samples every award had 1 supplier;
-- consortia would produce several rows. supplier_key pseudonymises individual entrepreneurs.
select
    a.tender_id,
    a.award_id,
    {{ json_value('sup', '$.identifier.scheme') }} as supplier_scheme,
    {{ json_value('sup', '$.identifier.id') }} as supplier_id,
    {{ party_key(json_value('sup', '$.identifier.scheme'), json_value('sup', '$.identifier.id')) }} as supplier_key,
    {{ is_individual(json_value('sup', '$.identifier.scheme'), json_value('sup', '$.identifier.id')) }} as is_individual,
    {{ json_value('sup', '$.name') }} as supplier_name,
    {{ json_value('sup', '$.address.region') }} as supplier_region,
    {{ json_value('sup', '$.scale') }} as supplier_scale
from {{ ref('stg_prozorro__awards') }} as a
{{ json_array_elements('a.suppliers_json', 'sup') }}
