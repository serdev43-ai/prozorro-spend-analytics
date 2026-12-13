-- Grain: one row per currency (UAH + currencies loaded from NBU).
select distinct
    currency_code,
    currency_name,
    currency_name_en
from {{ ref('stg_nbu__fx_rates') }}

union all

select
    'UAH',
    'Гривня',
    'Hryvnia'
