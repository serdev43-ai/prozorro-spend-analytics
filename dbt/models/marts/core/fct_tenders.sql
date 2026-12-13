{{ config(
    partition_by={'field': 'tender_year_month', 'data_type': 'int64',
                  'range': {'start': 201501, 'end': 203001, 'interval': 1}} if target.type == 'bigquery' else none,
    cluster_by=['procurement_method_type', 'region_code', 'cpv_division'] if target.type == 'bigquery' else none
) }}
-- Grain: one row per tender (latest version). Measures in UAH/USD/EUR at the NBU rate as of tender date.
-- Savings only for complete tenders with expected value > 0 and an active contract.
with t as (
    select
        *,
        {{ party_key('buyer_scheme', 'buyer_id') }} as buyer_key,
        coalesce(tender_date, date_created, date_modified) as event_ts
    from {{ ref('stg_prozorro__tenders') }}
),

items_div as (
    -- primary CPV division = most frequent division among items (tie -> lowest code)
    select
        tender_id,
        cpv_division
    from (
        select
            tender_id,
            substr(cpv_code, 1, 2) as cpv_division,
            count(*) as n
        from {{ ref('stg_prozorro__items') }}
        where cpv_code is not null
        group by tender_id, substr(cpv_code, 1, 2)
    ) as x
    where true
    qualify row_number() over (partition by tender_id order by n desc, cpv_division asc) = 1
),

competition as (
    select
        tender_id,
        count(*) as n_lots,
        sum(n_valid_bids) as n_valid_bids,
        max(case when has_published_bids then 1 else 0 end) = 1 as has_published_bids,
        max(n_valid_bids) as max_valid_bids_per_lot
    from {{ ref('int_tenders__competition') }}
    group by tender_id
),

contracts as (
    select
        tender_id,
        sum(case when contract_status = 'active' then value_uah end) as contracted_value_uah,
        sum(case when contract_status = 'active' then value_net_uah end) as contracted_value_net_uah,
        sum(case when contract_status = 'active' then value_usd end) as contracted_value_usd,
        sum(case when contract_status = 'active' then value_eur end) as contracted_value_eur,
        sum(case when contract_status = 'active' then 1 else 0 end) as n_active_contracts
    from {{ ref('int_contracts__fx') }}
    group by tender_id
),

awards as (
    select
        a.tender_id,
        sum(case when a.award_status = 'active' then a.value_amount * fx.rate_uah end) as awarded_value_uah
    from {{ ref('stg_prozorro__awards') }} as a
    inner join t on a.tender_id = t.tender_id
    left join {{ ref('int_fx__daily_asof') }} as fx
        on
            {{ ts_date('a.award_date') }} = fx.date_day
            and coalesce(a.value_currency, t.value_currency) = fx.currency_code
    group by a.tender_id
),

joined as (
    select
        t.tender_id,
        t.tender_public_id,
        t.status,
        t.procurement_method_type,
        t.procurement_method,
        t.main_procurement_category,
        t.event_ts as tender_ts,
        {{ ts_date('t.event_ts') }} as tender_date,
        t.date_modified,
        coalesce(b.buyer_sk, '-1') as buyer_sk,
        t.buyer_key,
        t.buyer_kind,
        coalesce(ra.region_code, 'UNKNOWN') as region_code,
        coalesce(i.cpv_division, '00') as cpv_division,
        coalesce(m.is_competitive, true) as is_competitive,
        t.value_currency,
        t.value_amount as expected_value,
        {{ money('t.value_amount * fx.rate_uah') }} as expected_value_uah,
        {{ money(dbt_utils.safe_divide('t.value_amount * fx.rate_uah', 'usd.rate_uah')) }} as expected_value_usd,
        {{ money(dbt_utils.safe_divide('t.value_amount * fx.rate_uah', 'eur.rate_uah')) }} as expected_value_eur,
        coalesce(c.n_lots, 1) as n_lots,
        coalesce(c.n_valid_bids, 0) as n_valid_bids,
        coalesce(c.has_published_bids, false) as has_published_bids,
        coalesce(c.max_valid_bids_per_lot, 0) = 1 and coalesce(c.has_published_bids, false) as is_single_bid,
        aw.awarded_value_uah,
        ct.contracted_value_uah,
        -- savings compare like with like: net contract value when the expected value excludes VAT
        case
            when t.value_vat_included = false then coalesce(ct.contracted_value_net_uah, ct.contracted_value_uah)
            else ct.contracted_value_uah
        end as contracted_value_savings_basis_uah,
        ct.contracted_value_usd,
        ct.contracted_value_eur,
        coalesce(ct.n_active_contracts, 0) as n_active_contracts
    from t
    {{ scd2_join(ref('dim_buyer'), 'b', 'buyer_key', 't.buyer_key', 't.event_ts') }}
    left join {{ ref('region_aliases') }} as ra on lower(trim(t.buyer_region)) = ra.alias_normalised
    left join items_div as i on t.tender_id = i.tender_id
    left join {{ ref('procurement_methods') }} as m on t.procurement_method_type = m.procurement_method_type
    left join {{ ref('int_fx__daily_asof') }} as fx
        on {{ ts_date('t.event_ts') }} = fx.date_day and t.value_currency = fx.currency_code
    left join {{ ref('int_fx__daily_asof') }} as usd
        on {{ ts_date('t.event_ts') }} = usd.date_day and usd.currency_code = 'USD'
    left join {{ ref('int_fx__daily_asof') }} as eur
        on {{ ts_date('t.event_ts') }} = eur.date_day and eur.currency_code = 'EUR'
    left join competition as c on t.tender_id = c.tender_id
    left join contracts as ct on t.tender_id = ct.tender_id
    left join awards as aw on t.tender_id = aw.tender_id
)

select
    *,
    {{ date_key('tender_date') }} as date_key,
    {{ year_month('tender_date') }} as tender_year_month,
    case
        when status = 'complete' and expected_value_uah > 0 and contracted_value_savings_basis_uah is not null
            then {{ money('expected_value_uah - contracted_value_savings_basis_uah') }}
    end as savings_uah,
    case
        when status = 'complete' and expected_value_uah > 0 and contracted_value_savings_basis_uah is not null
            then cast(
                (expected_value_uah - contracted_value_savings_basis_uah) / expected_value_uah as {{ type_double() }}
            )
    end as savings_pct
from joined
