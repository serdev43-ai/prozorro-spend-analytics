-- Grain: one row per procurement method type (seed), plus an UNKNOWN member.
select
    procurement_method_type,
    procurement_method,
    is_competitive,
    is_above_threshold,
    description_en,
    description_uk
from {{ ref('procurement_methods') }}

union all

select
    'UNKNOWN',
    null,
    true,
    null,
    'Unknown method',
    null
