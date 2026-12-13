-- A contract date after today (UTC, one day of slack for the timezone boundary) means a parsing or
-- timezone bug upstream. Error: blocks the marts.
select
    tender_id,
    contract_id,
    contract_ts,
    contract_date
from {{ ref('fct_contracts') }}
where contract_date > {{ dbt.dateadd('day', 1, 'current_date') }}
