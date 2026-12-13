# Privacy

Prozorro is public data, but some suppliers are **individual entrepreneurs (ФОП)**: their identifier
is a personal tax number (RNOKPP, 10 digits under scheme `UA-EDR`) and their name is a person's name.
7 of 20 awards in the recorded sample were to individuals (docs/sources.md).

| Layer | What is stored | Who can see it |
|---|---|---|
| bronze (`data/bronze`, local disk, git-ignored) | Full API documents as published | Only the operator's machine |
| raw (DuckDB / BigQuery `raw`) | Projection; child arrays without `contactPoint`, `signerInfo`, documents, free text. Supplier names and ids are kept (needed for keys) | Warehouse users only |
| staging | Same as raw, typed | Warehouse users only; never exported |
| intermediate, marts, dashboard | Individuals pseudonymised | Public |

## Pseudonymisation

- Rule: a party is an individual when `identifier.scheme = 'UA-EDR'` and `identifier.id` is exactly
  10 digits (macro `is_individual`). Legal entities (8-digit EDRPOU) are public by law and kept.
- Key: `IND:` + first 16 hex chars of `sha256(PII_SALT || rnokpp)` (macro `party_key`).
- Name: `Individual entrepreneur #` + first 8 hex chars of the same hash (macro `party_name`).
- The salt lives only in `.env` / CI secrets (`PII_SALT`). The 10-digit space is small (10^10), so
  the hash is only safe while the salt is long and secret: generate it with `openssl rand -hex 32`
  and never commit it. Rotating the salt changes every individual's key (history stays consistent
  because all marts are rebuilt).
- Applied to suppliers (`int_suppliers__versions`, `stg_prozorro__award_suppliers.supplier_key`),
  bidders (`stg_prozorro__bid_tenderers.tenderer_key`) and, defensively, buyers.
- Guard: dbt test `assert_no_personal_identifiers_in_marts` fails the build if a raw RNOKPP-shaped
  key or a real individual's name reaches marts.

## Fixtures in the public repository

Recorded API responses in `tests/fixtures/prozorro/` are passed through
`scripts/pseudonymise_fixtures.py`: individual RNOKPP → deterministic fake starting with `00000`
(no living person has a birth-date prefix of 00000), names → `ФОП <hash>`, every contact person's
name/email/phone/IBAN → fake values on `example.org` / `+38000…`. `tests/unit/test_fixtures_privacy.py`
scans all fixtures on every CI run.
