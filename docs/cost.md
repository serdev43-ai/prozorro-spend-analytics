# Cost

Budget: **$0**, with no credit card anywhere. Every component is free or local.

| Component | Plan | Cost | Notes |
|---|---|---|---|
| Prozorro public API, NBU API | public, no key | $0 | ≤ 5 rps, generic User-Agent (ADR-0009) |
| Ingestion, bronze, DuckDB, dbt, Airflow | local (Docker) | $0 | runs on the owner's machine |
| BigQuery | Sandbox (no billing account) | $0 | 10 GiB storage, 1 TiB query/month, 60-day expiry (ADR-0003) |
| Terraform state | local backend | $0 | no remote state bucket |
| GitHub Actions, Pages | free for public repositories | $0 | CI, prod dbt via WIF, dashboard |
| Telegram alerts | bot API | $0 | optional; falls back to a log line |

## Measured local footprint (2026-12-14, after the 22-day backfill)

| Item | Size | Source |
|---|---|---|
| Bronze Prozorro (8 853 versions, 2026-11-14..12-13, 2 % sample) | 44.1 MB on disk (zstd); 239.6 MB of JSON payload | `du`, `sum(length(payload))` |
| Bronze total (incl. NBU 2026) | 46 MB | `du -sh data/bronze` |
| DuckDB warehouse (raw + staging views + marts + snapshots + ops) | 71 MB | `ls -l data/warehouse/psa.duckdb` |
| Dashboard export (15 Parquet files) | 951 140 bytes | `_export.json` |
| Airflow image | 4.79 GB | `docker images` |
| Dashboard `node_modules` | 907 MB | `du -sh dashboard/node_modules` |

About 5 KB per tender version in bronze. The full feed at about 30 000 versions per day would be
about 150 MB of bronze per day, and the details walk would take about 100 min per day at 5 rps
(ADR-0009). That is why the default is a 2 % sample.

## BigQuery Sandbox usage

Measured 2026-12-20 in project `prozorro-spend-analytics-14136` after loading 2026-11-14..12-19
(2 % sample) and one `dbt build --target prod`.

| Item | Measured | Limit | Share | Source |
|---|---|---|---|---|
| Storage: `raw` (3 tables) | 43 113 417 bytes | | | `<dataset>.__TABLES__` |
| Storage: `marts` (26 tables) | 23 212 243 bytes | | | `<dataset>.__TABLES__` |
| Storage: `ops`; `staging` and `intermediate` are views | 24 593 bytes; 0 | | | `<dataset>.__TABLES__` |
| Storage total | 66.4 MB | 10 GiB | 0.6 % | |
| First full load (389 partition jobs + 2 ops tables) | 397 load jobs, 43.2 MB | load jobs are free | | `INFORMATION_SCHEMA.JOBS` |
| One `dbt build --target prod` (178 nodes, 76 s) | 180 query jobs: 330 MB processed, 1.97 GB billed | 1 TiB/month | 0.18 % per run | `INFORMATION_SCHEMA.JOBS` |
| 30 daily prod runs (projection from the run above) | about 59 GB billed | 1 TiB/month | about 5.7 % | arithmetic |

Billed is six times processed because BigQuery bills at least 10 MiB per query, and dbt runs a query
per model and per test. `INFORMATION_SCHEMA.TABLE_STORAGE` is not readable in this Sandbox project
("Access Denied" for the owner), so storage comes from `__TABLES__`.

Guardrails that are already in place:
- Load jobs only, no streaming or DML (CI guard `make dbt-guard`), so nothing needs billing.
- The raw layer receives a contract-projected table, not the full JSON payload (ADR-0004), to stay
  well below 10 GiB.
- Integer-range partitions and clustering keep dashboard and dbt scans small (ADR-0005).
