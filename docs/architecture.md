# Architecture

```mermaid
flowchart LR
    subgraph sources[Public APIs]
        P[Prozorro API 2.5<br/>change feed + tender details]
        N[NBU exchange_site<br/>daily FX rates]
    end

    subgraph local[Owner's machine: docker compose]
        direction TB
        AF[Airflow 3.4<br/>LocalExecutor]
        B[(bronze Parquet<br/>data/bronze, manifests)]
        Q[(quarantine)]
        O[(ops parquet<br/>ingest_runs, drift log)]
        D[(DuckDB<br/>raw + ops + marts)]
        DBTL[dbt build<br/>target dev]
    end

    subgraph gcp[BigQuery Sandbox: $0, no billing]
        R[(raw / ops<br/>integer-range partitions)]
        M[(staging / intermediate / marts)]
    end

    GH[GitHub Actions<br/>CI on DuckDB fixtures<br/>prod-dbt.yml via OIDC]
    EV[Evidence dashboard<br/>static, from exported Parquet]

    P -- "≤ 5 rps, 2 % sample" --> AF
    N --> AF
    AF --> B
    AF --> Q
    AF --> O
    B -- "psa load duckdb<br/>DELETE+INSERT per partition" --> D
    D --> DBTL --> D
    B -- "psa load bigquery<br/>load job, table$day WRITE_TRUNCATE" --> R
    O --> R
    GH -- "dbt build --target prod" --> M
    R --> M
    D -- "psa export-marts" --> EV
```

## Why ingestion runs locally and only dbt runs in the cloud

- **The feed walk is long and stateful.** A weekday of Prozorro changes is 16 000–30 000 versions in
  up to 30 list pages, plus detail requests at ≤ 5 rps. In the 2026-11-14..12-05 Airflow backfill
  (2 % sample), a weekday took 94–226 s end to end (median 158 s, 290–459 details) and a weekend
  day 9–23 s; 22 days took 42 min with one window on the API at a time. A full day without
  sampling would be about 100 min (ADR-0009).
  That is fine for a long-lived local scheduler, but a poor fit for 6-hour CI jobs on a schedule.
- **Bronze is the source of truth** and must be durable. Locally it is plain Parquet with manifests;
  in the cloud it would need a bucket, and GCS requires billing. The Sandbox expires tables after
  60 days, so BigQuery holds a *copy* that `psa bq-rehydrate` can rebuild at any time (ADR-0003).
- **dbt is stateless and cheap**, so it runs anywhere. GitHub Actions authenticates through
  Workload Identity Federation (no key files) and builds the prod marts from the raw tables
  that were already loaded.

## Layers

| Layer | Where | Written by | Idempotency |
|---|---|---|---|
| bronze | `data/bronze/<source>/<table>/<partition>=<date>/` | ingestion | union with existing rows, dedupe on key, atomic rename, manifest with sha256 (ADR-0002) |
| quarantine | `data/quarantine/` | contract validation | records that fail the data contract; batch fails above 1 % (ADR-0004) |
| raw | DuckDB `raw.*`, BigQuery `raw.*` | `psa load duckdb|bigquery` | partition replace (DELETE+INSERT in one transaction / `table$N` WRITE_TRUNCATE); ledger of manifest hashes |
| staging / intermediate | views | dbt | rebuilt on every run |
| marts | tables | dbt | `create or replace`; SCD2 derived from history, never MERGE (ADR-0003) |
| ops | DuckDB `ops.*`, `marts.ops_*` | pipeline, `psa ops ingest-dbt-artifacts`, dbt | append per run id, rebuilt marts |

## Orchestration

Four DAGs, chained by Airflow assets (ADR-0008):

```
prozorro_ingest (daily, catchup) ──▶ bronze://prozorro/tenders ─┐
nbu_fx_ingest   (daily, catchup) ──▶ bronze://nbu/fx_rates ─────┴─(either)─▶ warehouse_load
warehouse_load: load_duckdb → reconcile ──▶ warehouse://psa/raw ──▶ dbt_build
                load_bigquery (if WAREHOUSE_TARGETS has bigquery)
dbt_build: deps → source freshness → build → ingest_artifacts → notify_success ──▶ warehouse://psa/marts
```

Two pools protect shared resources:
- `prozorro_api` (1 slot): at most one window walks the API at a time, even during a backfill
  that runs 10 DAG runs at once.
- `duckdb_writer` (1 slot): DuckDB allows a single writing process, and a reader in another
  process also fails while the write lock is held.

## Environments

| Target | Engine | Used by |
|---|---|---|
| `dev` | DuckDB file `data/warehouse/psa.duckdb` | local runs, Airflow |
| `ci` | DuckDB file built from recorded fixtures | GitHub Actions on every push |
| `prod` | BigQuery Sandbox | `prod-dbt.yml` |
| `prod_md` | MotherDuck | fallback if the Sandbox becomes unusable (ADR-0003) |
