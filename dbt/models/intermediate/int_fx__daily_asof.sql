-- Grain: one row per (date_day, currency_code). As-of rate = latest NBU rate on or before the day,
-- forward-filled over a calendar spine (covers holidays and any gaps in the source).
-- UAH is added with rate 1 so that conversions are uniform.
with spine as (
    {{ dbt_utils.date_spine(
        datepart="day",
        start_date="cast('" ~ var('date_spine_start') ~ "' as date)",
        end_date="cast('" ~ var('date_spine_end') ~ "' as date)"
    ) }}
),

days as (
    select cast(date_day as date) as date_day from spine
),

rates as (
    select
        rate_date,
        currency_code,
        rate_uah
    from {{ ref('stg_nbu__fx_rates') }}
),

currencies as (
    select distinct currency_code from rates
),

grid as (
    select
        d.date_day,
        c.currency_code
    from days as d
    cross join currencies as c
),

filled as (
    select
        g.date_day,
        g.currency_code,
        last_value(r.rate_uah ignore nulls) over (
            partition by g.currency_code order by g.date_day
            rows between unbounded preceding and current row
        ) as rate_uah,
        last_value(r.rate_date ignore nulls) over (
            partition by g.currency_code order by g.date_day
            rows between unbounded preceding and current row
        ) as rate_date_used
    from grid as g
    left join rates as r
        on g.date_day = r.rate_date and g.currency_code = r.currency_code
)

select
    date_day,
    currency_code,
    rate_uah,
    rate_date_used,
    rate_date_used < date_day as is_carried_forward
from filled
where rate_uah is not null

union all

select
    date_day,
    'UAH' as currency_code,
    cast(1 as {{ dbt.type_numeric() }}) as rate_uah,
    date_day as rate_date_used,
    false as is_carried_forward
from days
