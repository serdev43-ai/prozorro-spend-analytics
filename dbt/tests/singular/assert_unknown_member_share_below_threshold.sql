{{ config(severity='warn') }}
-- SCD2 as-of lookup coverage: a fact row maps to the unknown member ('-1') when its natural key has
-- no dimension version valid at the event time. Warn if that happens for more than 0.5 % of rows
-- (rows without a natural key at all, e.g. a contract whose award has no supplier, are excluded).
with shares as (
    select
        'fct_tenders.buyer_sk' as fk,
        count(*) as n_rows,
        sum(case when buyer_sk = '-1' then 1 else 0 end) as n_unknown
    from {{ ref('fct_tenders') }} where buyer_key is not null
    union all
    select
        'fct_contracts.buyer_sk',
        count(*),
        sum(case when buyer_sk = '-1' then 1 else 0 end)
    from {{ ref('fct_contracts') }} where buyer_key is not null
    union all
    select
        'fct_contracts.supplier_sk',
        count(*),
        sum(case when supplier_sk = '-1' then 1 else 0 end)
    from {{ ref('fct_contracts') }} where supplier_key is not null
    union all
    select
        'fct_awards.supplier_sk',
        count(*),
        sum(case when supplier_sk = '-1' then 1 else 0 end)
    from {{ ref('fct_awards') }} where supplier_key is not null
)

select
    fk,
    n_rows,
    n_unknown,
    1.0 * n_unknown / n_rows as unknown_share
from shares
where n_rows > 0 and 1.0 * n_unknown / n_rows > 0.005
