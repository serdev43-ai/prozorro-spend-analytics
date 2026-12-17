# CLAUDE.md — prozorro-spend-analytics

Batch ELT: Prozorro API + NBU FX → bronze Parquet (local) → raw (DuckDB dev/CI, BigQuery Sandbox prod) → dbt (staging → intermediate → Kimball marts, SCD2) → Evidence dashboard. Airflow 3.4 (Docker, LocalExecutor) orchestrates.

## Working rules
1. Work phase by phase; small Conventional Commits (feat:, fix:, test:, docs:, chore:, ci:, refactor:).
2. Commits are authored by the repo owner (local git config). No AI attribution or Co-Authored-By trailers in commit messages.
3. Run `make lint typecheck test` (and `make dbt-build TARGET=ci` once dbt exists) before every commit; never commit red.
4. Never fabricate data, API fields, numbers or screenshots. If it was not run, do not claim it.
5. Never commit secrets, `.env`, tfstate, service-account JSON. Personal data of individual entrepreneurs is pseudonymised in fixtures, marts and dashboard.
6. When an API/library behaves differently than assumed: inspect reality, adapt, record an ADR with evidence (date, URL, sample).
7. Ask the owner only for: accounts, tokens/keys, `terraform apply`, anything that could cost money.
8. Boring, documented solutions; comments explain "why".

## Commands
- `make setup` — uv sync + pre-commit install
- `make lint` / `make fmt` / `make typecheck` / `make test` / `make test-live`
- `psa --help` — CLI (ingest, load, backfill, bq-rehydrate, export-marts)
- `psa ingest prozorro --start D --end D+1 [--sample-pct 2] [--max-tenders N]` / `psa ingest nbu --start --end`
- `psa backfill --start --end [--source prozorro|nbu|all]`
- `psa load duckdb [--start --end] [--changed-only]` → `make dbt-deps && make dbt-build TARGET=dev`
- `make dbt-ci` — fixture bronze (Dec 6–10 scenario) + snapshot replay + `dbt build --target ci`; `make sqlfluff`
- `make image` / `make up` / `make down` / `make test-dags` / `make unpause` / `make airflow-backfill START END` / `make trigger-range START END [MAX]` (run with `AIRFLOW_UID=$(id -u)`)
- `make dq-demo-fail` (needs `make dbt-ci`), `make dq-reconcile`, `make dbt-unit`, `psa ops ingest-dbt-artifacts`
- `make export-marts` / `make dashboard-build` / `make dashboard-screenshots` / `uv run python scripts/dashboard_spot_checks.py`; drills: `uv run python scripts/faults.py <storm|kill|drift|dupes> --day D --max 40`
- `uv run python scripts/data_model_report.py` → paste into docs/data_model.md (real numbers only)
- `uv run python scripts/gen_contract.py data/bronze/prozorro/tenders > contracts/prozorro_tender.v2.yaml` (contract regeneration, review diff)
- Fault drills: `FAULT_HTTP_429_RATE`, `FAULT_HTTP_500_RATE`, `FAULT_TIMEOUT_RATE`, `FAULT_DRIFT_RATE`, `FAULT_DUPLICATE_PAGES`, `FAULT_KILL_AFTER_N`

## Layout
`src/psa/` package · `dags/` Airflow · `dbt/` dbt project · `contracts/` data contracts · `infra/terraform/` · `dashboard/` Evidence · `docs/` (ADRs in `docs/adr/`) · `tests/{unit,integration,fixtures}`

## Verified facts (grow per phase; details in docs/sources.md)
- Prozorro feed: offset accepts epoch float or ISO; `next_page.offset` = `<epoch>.<ms>.<n>.<hash>`; max limit 1000 (silently capped); ordered by server time, `dateModified` can lag ~1.4 s → walk with 2-min grace and filter by item `dateModified`. Head = empty `data` + `next_page`.
- ~30k tender versions/day (29 757 on 2026-12-10). Full details ≈ 100 min/day at 5 rps → default deterministic sample `PROZORRO_SAMPLE_PCT` (ADR-0009).
- `SESSION` cookie (not `SERVER_ID`); no rate-limit headers; detail 404 for unknown id.
- `contracts[]` in tender docs has no `dateSigned`/`suppliers` → supplier via `awardID`, date via `contracts[].date`. `numberOfBids` absent. Classification scheme `ДК021`.
- Supplier ids: UA-EDR 8 digits (legal entity) or 10 digits (individual entrepreneur, pseudonymise).
- NBU range endpoint `NBU_Exchange/exchange_site?start&end&json` returns all ~45 currencies for every calendar day incl. weekends; use `rate_per_unit`.
- Airflow 3.4.1 constraints pin httpx 0.28.1, pyarrow 25.0.1, tenacity 9.1.4 — keep project ranges compatible.
- dbt-bigquery 1.12.5 requires tenacity < 9.2.
- Reading bronze dirs with pyarrow: pass `partitioning=None` (files already carry the partition column).
- `reporting` tenders may have no top-level `value` (contract v2, ADR-0011); `procuringEntity.signerInfo` is personal data, opaque.
- DuckDB 2.0: relations have no `.fetchone()`; use `con.execute(sql).fetchall()`.
- Contract `value.amount` is gross; when the tender's `valueAddedTaxIncluded=false` compare with `amountNet` (ADR-0010).
- CPV `99999999-9` is Prozorro's "not elsewhere classified" placeholder (division 99, not CPV 2008).
- Airflow 3.4: `schedule="@daily"` → empty data interval (CronTriggerTimetable); use `CronDataIntervalTimetable`. Manual runs have no data interval → pass params start/end. `backfill create --to-date` is inclusive. Every task opening DuckDB goes in pool `duckdb_writer` (a reader also fails on the write lock).
- dbt 1.12: generic test args go under `arguments:`; `dbt.type_float()` is 32-bit on DuckDB → `type_double()` macro.
- Party ids as published carry spaces/tabs/backticks, passport numbers and 10-digit ids under UA-FIN: normalise first; only a 5–8 digit UA-EDR id is public (incident I7, docs/runbook.md).
- Evidence template moved to Evidence Studio (2026-08-20); dashboard pins open-source Evidence 40.1.8 via the template lockfile, `npm ci` only (ADR-0012). Evidence crashes on a 0-row Parquet source; numbers arrive as doubles (cast before formatting). With `deployment.basePath` the site still lands in `build/`; write page links as absolute `/page` (Evidence adds the base), never relative.
- The Airflow image bakes in `src/psa`; `dags/` and `dbt/` are mounted. Rebuild the image after changing `src/psa`.
- Asset events queue one downstream run each (a 22-day backfill queued 54 warehouse_load runs); loads are changed-only, so they are cheap.
