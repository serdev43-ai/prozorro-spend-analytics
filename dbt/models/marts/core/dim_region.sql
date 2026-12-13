-- Grain: one row per region (ISO 3166-2:UA), including UNKNOWN.
select
    region_code,
    region_name_uk,
    region_name_en,
    region_type
from {{ ref('regions') }}
