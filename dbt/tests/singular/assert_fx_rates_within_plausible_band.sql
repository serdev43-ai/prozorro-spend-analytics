{{ config(severity='warn') }}
-- Sanity band for the official UAH rate of the currencies the marts convert into. A value outside
-- it usually means a unit error (rate per 100 units, kopecks) rather than a real market move.
-- 2026 NBU rates: USD ~41-43, EUR ~45-50 (data/bronze/nbu); the band is deliberately wide.
select
    rate_date,
    currency_code,
    rate_uah
from {{ ref('stg_nbu__fx_rates') }}
where
    (currency_code = 'USD' and (rate_uah < 20 or rate_uah > 80))
    or (currency_code = 'EUR' and (rate_uah < 20 or rate_uah > 90))
