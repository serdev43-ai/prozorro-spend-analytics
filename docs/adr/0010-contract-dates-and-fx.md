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
  tenders with expected value > 0. VAT flags may differ between expected and contract value; this
  produces negative savings for some tenders and is documented as a limitation rather than
  "corrected" by guessing.

## Consequences

- Fetching the contracting API would give signing dates and amendments — listed as a next step in
  scaling_100x.md.
