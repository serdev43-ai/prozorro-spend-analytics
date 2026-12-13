# ADR-0011: Tender contract v2, `value` is optional

- Status: accepted
- Date: 2026-12-13
- Supersedes: the `value` requirement in `contracts/prozorro_tender.v1.yaml` (ADR-0004)

## Context

Contract v1 was generated from 18 recorded fixtures and marked `value`, `value.amount` and
`value.currency` as required. The first multi-day backfill (2% sample, 2026-12-06..12) failed on
2026-12-08: `QuarantineThresholdExceeded: 7/561 records quarantined (1.25% > 1.00%); first reason:
value: missing`. Across 2026-12-07 and 2026-12-08, all 10 quarantined documents were
`procurementMethodType = reporting`, `status = complete`, with no top-level `value` and no `lots`.
Direct-award reports (`reporting`) may be published without an expected value; the contract value then
sits only under `contracts[].value`. So the contract was wrong, not the data.

The same run logged two new fields as drift (WARN): `procuringEntity.signerInfo.*` (name, position
and contact details of the signatory, which is personal data) and `contractTemplateName`.

## Decision

- Publish `contracts/prozorro_tender.v2.yaml` (version 2.0.0, a breaking change for consumers that
  relied on `value` being present). `value` is optional. `value.amount` and `value.currency` stay
  required *when `value` is present*: the drift detector checks a nested requirement only if its parent
  object exists.
- `signerInfo` is opaque in the contract: it is known, never modelled, and dropped by the raw
  projection, so no signatory personal data reaches bronze columns or the warehouse.
- `contractTemplateName` is added as a known optional field.
- The Pydantic mirror (`CONTRACT_VERSION = "prozorro_tender.v2"`) makes `value` optional. v1 stays in
  the repository for history and is still validated against the ODCS schema in CI.
- Bronze file names include the contract version, so the next write to a partition consolidates the v1
  file into a single v2 file (union-then-truncate, see ADR-0002). No separate migration is needed.
- In dbt, `fct_tenders.expected_value_uah` is `not_null` only for non-`reporting` tenders; savings are
  computed only where an expected value exists.

## Consequences

- The quarantine threshold did its job: it stopped the run before the bronze write and left a
  reproducible sample in `data/quarantine/`. The fix was a contract change, not a raised threshold.
- Spend analytics for `reporting` tenders rely on contract values, not expected values.
- Contracts generated from a small fixture set over-constrain. Regenerate from a multi-day bronze
  sample before tightening a requirement.
