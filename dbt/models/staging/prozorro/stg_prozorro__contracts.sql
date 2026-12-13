-- Grain: one row per (tender_id, contract_id).
-- The tender document carries no dateSigned and no suppliers for contracts (docs/sources.md):
-- the supplier comes from the award (award_id) and contract_date is the contract's `date`.
select
    t.tender_id,
    {{ json_value('c', '$.id') }} as contract_id,
    {{ json_value('c', '$.contractID') }} as contract_public_id,
    {{ json_value('c', '$.awardID') }} as award_id,
    {{ json_value('c', '$.status') }} as contract_status,
    {{ to_utc_ts(json_value('c', '$.date')) }} as contract_date,
    {{ to_utc_ts(json_value('c', '$.dateSigned')) }} as date_signed,
    {{ money(json_value('c', '$.value.amount')) }} as value_amount,
    {{ money(json_value('c', '$.value.amountNet')) }} as value_amount_net,
    upper({{ json_value('c', '$.value.currency') }}) as value_currency
from {{ ref('stg_prozorro__tenders') }} as t
{{ json_array_elements('t.contracts_json', 'c') }}
