# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), versions follow [SemVer](https://semver.org/). Entries are grouped from Conventional Commits.

## [Unreleased]

### Changed
- Dashboard data refreshed to the 2026-12-19 window (11 993 tender versions); README answers,
  `docs/data_model.md`, spot checks, screenshots and the GIF regenerated from it.

### Added
- Animated dashboard tour `docs/img/dashboard-tour.gif` (`make dashboard-gif`), shown in the README.

### Fixed
- Export privacy guard no longer flags dbt invocation UUIDs that happen to contain ten digits in
  a row (`…-2f2525457228`); a real 10-digit id next to one is still caught.
- "Top 20 buyers" chart labels bars with the rank and the first 40 characters; full buyer names
  had squeezed the bars out of the chart since the first build.

## [1.0.0] - 2026-12-20

### Fixed
- Seeds declare string columns per target (`varchar` broke the first BigQuery build), and prod
  builds skip unit tests, whose fixed salt tripped the prod `PII_SALT` guard.
- Ingestion DAGs retry for about 13 hours, so a night with the laptop asleep no longer loses a day
  (runbook I8).
- The dashboard deploys from `build/` and keeps page links absolute; the first Pages build failed
  on a relative link.
- `warehouse_load.reconcile` checks only the partitions its load considered; during a backfill it
  failed on days published after the load (ADR-0008).
- Prod dbt targets refuse to compile without a secret `PII_SALT` of at least 32 characters.
- Data contracts ship inside the wheel (`psa/_contracts`), so an installed `psa` validates without the repo.
- Savings compare expected and contract values on the same VAT basis (ADR-0010).

### Changed
- Tender data contract v2 (ADR-0011): `value` is optional because `reporting` tenders may omit it;
  `signerInfo` is opaque and `contractTemplateName` is known. Found by the quarantine threshold on the
  2026-12-08 backfill.

### Added
- BigQuery Sandbox prod, run for real (2026-12-19..20): Sandbox experiment (ADR-0003), Terraform
  apply, first load, dbt prod build with full DuckDB parity, partition measurements (ADR-0005) and
  usage figures (docs/cost.md). Scripts: `scripts/bq_sandbox_experiment.py`,
  `scripts/bq_partition_measurements.py`.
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
- Airflow 3.4.1 orchestration (ADR-0008): docker compose (LocalExecutor, Postgres), custom image with
  `psa` and a separate dbt venv, `prozorro_ingest` / `nbu_fx_ingest` with daily data intervals and
  catchup, asset-triggered `warehouse_load` and `dbt_build`, pools for API politeness and the DuckDB
  writer, Telegram alerts that fall back to a log line, DAG integrity tests built into the image in CI.
- BigQuery loader (`psa load bigquery`, `psa bq-rehydrate`): load jobs only, per-partition
  `table$<day_num>` WRITE_TRUNCATE on integer-range tables, explicit schema, job labels, retries on
  transient errors, whole-table fallback mode (ADR-0003, ADR-0005).
- Terraform for BigQuery datasets, a least-privilege loader service account and GitHub OIDC
  Workload Identity Federation; offline checks (fmt, validate, tflint, trivy) in CI.
- Pipeline health marts (`ops_ingest_runs_daily`, `ops_dbt_test_trend`, `ops_freshness`) and a
  freshness alert task; fault-injection drills (`scripts/faults.py`), runbook.
- `agg_supplier_cpv_year` for the concentration drill-down, reconciled with `agg_hhi_cpv_year`.
- `psa export-marts` with privacy and size guards, and an Evidence dashboard (10 pages) on the export,
  published to GitHub Pages (ADR-0012); spot checks in `docs/dashboard.md`.
- `make dbt-guard`: fails CI if the prod manifest has incremental models, snapshots or DML.
- `prod-dbt.yml`: manual or nightly `dbt build --target prod` with keyless auth.

[Unreleased]: https://github.com/serdev43-ai/prozorro-spend-analytics/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/serdev43-ai/prozorro-spend-analytics/releases/tag/v1.0.0
