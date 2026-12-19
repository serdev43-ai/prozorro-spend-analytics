# ADR-0003: BigQuery Sandbox as prod, under its no-DML constraint

- Status: accepted; confirmed by the Sandbox experiment on 2026-12-19
- Date: 2026-12-14

## Context

Budget is $0 with no credit card. BigQuery Sandbox gives a real cloud warehouse with no billing
account. Its limits drive the whole prod design, so they were checked before writing code.

### Verified in the documentation (read 2026-12-14)

Source: docs.cloud.google.com/bigquery/docs/sandbox (cloud.google.com redirects there). The page
shows no "last updated" date.

| Question | What the page says |
|---|---|
| Billing | Sandbox works "without providing a credit card or creating a billing account". |
| Unsupported | Streaming, DML statements, continuous queries, Data Transfer Service, edition-only features. Using them returns `billingNotEnabled`. |
| Expiration | Datasets have a default table expiration; tables, views and partitions expire after 60 days. |
| Can it be changed? | Not stated for the Sandbox. The page only says to update expirations after upgrading. |
| Storage | 10 GiB lifetime limit; "not refunded upon data deletion". |
| Queries | 1 TiB processed per month, same as the free tier. |
| Load jobs | Not listed as unsupported. The page does not mention them explicitly, so the experiment below confirms it. |

Source: docs.cloud.google.com/bigquery/docs/managing-partitioned-tables.
- Partition expiration is computed per partition, from the partition time in UTC.
- **Integer-range partitioned tables don't support partition expiration times.**

The trap: on a DAY-partitioned table, a partition for a date older than 60 days expires right after
it is loaded. Prozorro history is years old. Integer-range partitioning avoids this by design.

Not found in the docs: whether a load job may target `table$<n>` with WRITE_TRUNCATE on an
integer-range table. The docs show decorators for `bq cp` / `bq rm` (integer range: the start of the
range, e.g. `$20`) and for ingestion-time tables. The experiment decides.

### Verified in dbt-bigquery 1.12.5 source (installed package, 2026-12-14)

- `table` → `create or replace table … partition by range_bucket(…) cluster by …`
  (`macros/adapters.sql`, `macros/relations/partition.sql`). This is DDL and allowed.
- `view` → `create or replace view`. Allowed.
- `incremental` → default strategy `merge`; `insert_overwrite` and `microbatch` also emit DML
  (`macros/materializations/incremental.sql`). Blocked.
- snapshot → `snapshot_merge_sql` → `merge into` (dbt-core global project). Blocked.

## Decision

1. Every BigQuery write is a **load job** or DDL: raw via `psa load bigquery` (per-partition
   `table$<day_num>` with WRITE_TRUNCATE, explicit schema), marts via dbt `table`/`view`.
2. Raw and marts are **integer-range partitioned** (days since 2015-01-01 for raw, `yyyymm` for
   facts, ADR-0005), so partition expiration never applies.
3. SCD2 dimensions are derived from version history in SQL (`int_*__versions`). dbt snapshots stay
   on DuckDB only and prove that the result is equivalent (`assert_scd2_matches_snapshot`).
4. CI fails if the prod manifest has an incremental model, an enabled snapshot, or DML in SQL or
   hooks (`make dbt-guard`, `scripts/check_bq_materializations.py`).
5. Table expiration (60 days from creation) is handled operationally: local bronze is the source of
   truth, and `psa bq-rehydrate` reloads any range. The loader drops its ledger entries for a missing
   table, so a plain `make load-bq` also reloads everything after an expiry.
6. Terraform declares the 60-day dataset defaults while `sandbox = true`, so `plan` stays clean.
7. If the experiment shows that decorator loads are refused: `BQ_LOAD_MODE=table` (whole-table
   WRITE_TRUNCATE from all bronze partitions). If load jobs or CTAS are refused altogether: prod
   moves to MotherDuck (`prod_md`) with an ADR.

## Experiment (owner's Sandbox project): run 2026-12-19

`scripts/bq_sandbox_experiment.py` against project `prozorro-spend-analytics-14136` (no billing
account, location EU), in a throwaway dataset `adr0003_experiment` that was deleted afterwards.
Started 2026-12-19 13:20:02 UTC. Results, quoted from the script's JSON output:

| # | Check | Result |
|---|---|---|
| 0 | Defaults of a new dataset created without options | `default_table_expiration_ms` = `default_partition_expiration_ms` = 5 184 000 000 (60 days), forced by the Sandbox. |
| 1 | Load jobs into `t_int_range$100` (3 rows), `$101` (3 rows), then `$100` again (2 rows), all WRITE_TRUNCATE | All three jobs succeeded. `INFORMATION_SCHEMA.PARTITIONS`: `100` → 2 rows, `101` → 3 rows. Contents: day 100 = `d,e`, day 101 = `x,y,z`. **The decorator replaces only its own partition.** The table itself got `expires` = created + 60 days (2027-02-17). |
| 2 | One load into a DAY-partitioned table: a row dated 2025-12-19 and a row dated 2026-12-18 | The job reported 2 output rows, but a query right after returned only the 2026-12-18 row; `PARTITIONS` lists only `20261218`. **A partition older than 60 days is dropped immediately**, so DAY partitioning on historical dates loses data silently. |
| 3 | `create or replace table … as select` | Succeeded. |
| 4 | `MERGE` | `403 Forbidden`, reason `billingNotEnabled`: "DML queries are not allowed in the free tier." |
| 5 | Remove the table expiration (`expires = None`) | `403`: "Table expiration time must be less than 60 days while in sandbox mode." |

Outcome: the decision stands as written. `BQ_LOAD_MODE=partition` (the default) works, the
`table` fallback and the MotherDuck fallback are not needed, and the 60-day table expiration cannot
be lifted, so `psa bq-rehydrate` (decision 5) is required, not optional.

## Consequences

- No incremental models: each prod `dbt build` rebuilds the marts in full. At the 2 % sample this is
  a few MB per run, far below 1 TiB per month (docs/cost.md, after measuring).
- Bronze must be kept locally (or in any free object store). It is the only durable copy.
