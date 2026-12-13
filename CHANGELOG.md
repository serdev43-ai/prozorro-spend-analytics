# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [SemVer](https://semver.org/). Entries are grouped from Conventional Commits.

## [Unreleased]

### Fixed
- Savings compare expected and contract values on the same VAT basis (ADR-0010).

### Changed
- Tender data contract v2 (ADR-0011): `value` is optional because `reporting` tenders may omit it;
  `signerInfo` is opaque and `contractTemplateName` is known. Found by the quarantine threshold on the
  2026-12-08 backfill.

### Added
- Project scaffold: uv-managed Python package `psa`, typer CLI, pydantic-settings config, structlog JSON logs.
- Tooling: ruff, mypy (strict), pytest markers, pre-commit, GitHub Actions CI.
- Docs skeleton, ADR template, versions record.
- Prozorro ingestion: polite HTTP client (token bucket, tenacity retries honouring Retry-After, circuit breaker), change-feed walker with grace window, deterministic id sampling, detail fetcher with 404 handling.
- NBU FX ingestion from the range endpoint with bronze-as-cache.
- Bronze writer with union-then-truncate idempotency, atomic writes and per-partition manifests.
- ODCS v3.2.0 data contracts, Pydantic mirror, schema-drift log and quarantine with threshold failure.
- Run metrics in `data/ops/ingest_runs`, fault injection flags for failure drills.
- DuckDB raw loader (`psa load duckdb`): per-partition DELETE + INSERT in one transaction, load ledger.
- dbt project (DuckDB dev/ci, BigQuery prod): cross-db macros, staging, SCD2 buyer/supplier dimensions
  derived from version history (checked against dbt snapshots on DuckDB), Kimball facts, 8 aggregate marts.
- CI job building dbt on fixture bronze with day-by-day snapshot replay; sqlfluff (dbt templater).
- Data quality: 126 dbt data tests and 5 unit tests, severity policy, reconciliation tests,
  `psa dq reconcile` (→ `ops.dq_results`), `psa ops ingest-dbt-artifacts` (→ `ops.dbt_runs`),
  `make dq-demo-fail` in CI.
