-- Grain: one row per (rate_date, currency_code). Rates are UAH per 1 unit of currency.
select
    rate_date,
    upper(currency_code) as currency_code,
    currency_numeric,
    currency_name,
    currency_name_en,
    cast(rate_uah as {{ dbt.type_numeric() }}) as rate_uah,
    calc_date,
    _ingested_at
from {{ source('raw', 'nbu_fx_rates') }}
where true
qualify row_number() over (partition by rate_date, currency_code order by _ingested_at desc) = 1
