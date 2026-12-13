-- Reconciliation: contract amounts in the mart equal staging, per currency and month, so joins neither
-- drop nor fan out contracts. Month = month of dateSigned, else of contracts[].date; contracts with
-- neither date fall into month 0 on both sides.
with stg as (
    select
        value_currency as currency,
        coalesce({{ year_month(ts_date('coalesce(date_signed, contract_date)')) }}, 0) as ym,
        count(*) as n_contracts,
        sum(value_amount) as amount
    from {{ ref('stg_prozorro__contracts') }}
    group by 1, 2
),

mart as (
    select
        currency,
        case
            when fx_date_source in ('date_signed', 'contract_date') then signed_year_month else 0
        end as ym,
        count(*) as n_contracts,
        sum(value_amount) as amount
    from {{ ref('fct_contracts') }}
    group by 1, 2
)

select
    coalesce(s.currency, m.currency) as currency,
    coalesce(s.ym, m.ym) as ym,
    s.n_contracts as stg_contracts,
    m.n_contracts as mart_contracts,
    s.amount as stg_amount,
    m.amount as mart_amount
from stg as s
full outer join mart as m
    on coalesce(s.currency, '') = coalesce(m.currency, '') and s.ym = m.ym
where
    coalesce(s.n_contracts, 0) != coalesce(m.n_contracts, 0)
    or abs(coalesce(s.amount, 0) - coalesce(m.amount, 0)) > 0.01
