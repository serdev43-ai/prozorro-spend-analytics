{{ config(severity='warn', warn_if='>0') }}
-- Lists the most extreme savings for review: contracted value more than double the expected value
-- (savings_pct < -1) or more than 90 % below it. These are usually unit or currency errors in the
-- source (an amount entered in thousands), occasionally a real re-scoped tender.
select
    tender_id,
    tender_public_id,
    procurement_method_type,
    expected_value_uah,
    contracted_value_uah,
    savings_pct
from {{ ref('fct_tenders') }}
where savings_pct < -1 or savings_pct > 0.9
order by abs(savings_pct) desc
limit 20
