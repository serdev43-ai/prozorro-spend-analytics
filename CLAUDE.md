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

## Layout
`src/psa/` package · `dags/` Airflow · `dbt/` dbt project · `contracts/` data contracts · `infra/terraform/` · `dashboard/` Evidence · `docs/` (ADRs in `docs/adr/`) · `tests/{unit,integration,fixtures}`

## Verified facts (grow per phase)
- 2026-12-13: Prozorro feed `GET /api/2.5/tenders?limit=&opt_fields=` works without key; `next_page.offset` looks like `<epoch>.<frac>.<n>.<hash>`; response sets a `SESSION` cookie (not `SERVER_ID`). Timestamps carry +02:00/+03:00 offsets.
- 2026-12-13: NBU `statdirectory/exchange?valcode=USD&date=YYYYMMDD&json` returns `[{r030, txt, rate, cc, exchangedate, special}]`.
- Airflow 3.4.1 constraints pin httpx 0.28.1, pyarrow 25.0.1, tenacity 9.1.4 — keep project ranges compatible.
- dbt-bigquery 1.12.5 requires tenacity < 9.2.
