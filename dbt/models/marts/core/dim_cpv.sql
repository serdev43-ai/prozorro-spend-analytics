-- Grain: one row per CPV (ДК 021:2015) code seen in items, with its hierarchy.
with codes as (
    select
        cpv_code,
        cpv_description,
        date_modified
    from {{ ref('stg_prozorro__items') }}
    where cpv_code is not null
),

latest as (
    select
        cpv_code,
        cpv_description
    from codes
    where true
    qualify row_number() over (partition by cpv_code order by date_modified desc, cpv_description asc) = 1
)

select
    l.cpv_code,
    substr(l.cpv_code, 1, 2) as cpv_division,
    substr(l.cpv_code, 1, 3) as cpv_group,
    substr(l.cpv_code, 1, 4) as cpv_class,
    substr(l.cpv_code, 1, 5) as cpv_category,
    l.cpv_description,
    d.division_name_en
from latest as l
left join {{ ref('cpv_divisions') }} as d
    on substr(l.cpv_code, 1, 2) = d.cpv_division
