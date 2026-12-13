# ADR-0010: Contract dates, suppliers and FX conversion

- Status: accepted
- Date: 2026-12-13

## Context

The plan assumed `contracts[].dateSigned` and `contracts[].suppliers`. In the tender documents
returned by `/api/2.5/tenders/{id}` in December 2026 neither exists (docs/sources.md): contracts carry
`id, awardID, contractID, status, date, title, value{amount, amountNet, currency, valueAddedTaxIncluded}`.
Contract details now live in the separate contracting API.

## Decision

- Supplier of a contract = first supplier of the award referenced by `awardID`.
- Contract event date = `coalesce(dateSigned, contracts[].date, award date, tender date)`; the chosen
  source is stored in `fx_date_source` and the rate date actually used in `fx_rate_date_used`.
- "Contracted value" = contracts with status `active`; `pending` is not signed yet.
- FX: NBU rate as of the event date (latest rate on or before it, forward-filled on a calendar spine,
  `int_fx__daily_asof`). Non-UAH values convert to UAH first, then to USD/EUR by division.
- Savings compare the tender's expected value with active contracts' value, only for `complete`
  tenders with expected value > 0, **on the same VAT basis**: when the tender's
  `value.valueAddedTaxIncluded` is false, the contract's `value.amountNet` is used
  (`fct_tenders.contracted_value_savings_basis_uah`); otherwise the gross `value.amount`. Spend metrics
  (top buyers/suppliers, HHI) keep the gross contract amount, which is what is paid.

### Evidence for the VAT basis (dev run, 2% sample of 2026-12-06..12, 2 650 contracts)

The first build reported savings of -2.9 % for competitive and -4.5 % for non-competitive tenders.
The worst cases were exactly -20 %: Ukrainian VAT. Every contract carries `amountNet` (2 650 / 2 650).
Under tenders with `valueAddedTaxIncluded = false`, 215 of 1 982 contracts have
`amount = 1.2 × amountNet` (24 + 42 more at the 7 % rate across all tenders), so comparing a net
expected value with a gross contract value invents a 20 % overspend. After the change the same data
gives +1.2 % (competitive) and +0.1 % (non-competitive); a dbt unit test covers the rule.

## Consequences

- Fetching the contracting API would give signing dates and amendments — listed as a next step in
  scaling_100x.md.
