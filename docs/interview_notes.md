# Interview notes

## 2-minute pitch

Prozorro is Ukraine's public procurement system. Every tender is public, but only as a change feed
of JSON documents. I built a batch ELT pipeline that turns it into an analytical dataset: who buys
what from whom, how competitive it is, and where spending concentrates.

Airflow walks the feed every day, politely, at five requests a second, and lands raw JSON as
Parquet with manifests. The feed only shows the latest version of each tender, so a re-run never
overwrites a day: it unions with what we already captured. A data contract checks every record.
Drift is logged, and if more than 1 % of a batch breaks the contract, the batch stops before
anything is written.

The data is loaded into DuckDB locally and into the BigQuery Sandbox for prod, and one dbt
project builds a star schema with SCD2 buyers and suppliers and an as-of currency join. The
Sandbox forbids DML, so everything there is load jobs and CREATE OR REPLACE, and CI fails if anyone
adds a MERGE. Individual entrepreneurs are pseudonymised, and a static Evidence dashboard on GitHub
Pages answers seven business questions. It costs nothing to run.

## Five hard problems

1. **History from a feed that forgets.** Each tender appears once, at its latest version, so
   yesterday re-fetched today is smaller (the same day listed 31 034 versions one day and 28 832
   the next). Solution: union-then-truncate per partition, keyed on (tender_id, dateModified).
   Re-runs give identical partition hashes.
2. **A warehouse that forbids writes.** The BigQuery Sandbox has no DML, and partitions on a time
   column expire 60 days after the partition date. Solution: load jobs into `table$<day>` of
   integer-range tables, SCD2 rebuilt from history instead of snapshots (and proven equal to dbt
   snapshots on DuckDB), and a CI guard on the dbt manifest.
3. **A contract that was too strict.** Contract v1 came from 18 fixtures. On the first real
   backfill, 7 of 561 records broke it (`reporting` tenders have no `value`), and the threshold
   stopped the batch. Fixed with contract v2 and an ADR, not by raising the threshold.
4. **A privacy rule that matched the wrong way.** "10 digits under UA-EDR = person" missed ids with
   spaces, tabs, backticks or passport numbers. The export guard caught 57 supplier versions before
   anything was published. The new rule is "public only if it is an 8-digit EDRPOU", with a unit
   test and a mutation check.
5. **Orchestration under a backfill.** Airflow 3 differed from the plan: cron schedules had empty
   data intervals, backfills ran 10 runs at once, reconcile raced newly published days, DuckDB's
   single writer failed tasks, and a retry overwrote its first attempt's metrics. Each one is
   fixed, tested and written up in the runbook.

## Numbers to remember (all from real runs, 2026-12-13/14)

| What | Number | Where |
|---|---|---|
| Tender versions changed per day (full feed) | about 30 000 (29 757 on 2026-12-10) | docs/sources.md |
| Default sample | 2 % by tender id hash | ADR-0009 |
| Ingest window, weekday (2 % sample) | 94–226 s, median 158 s | runbook g |
| 22-day Airflow backfill | 42 min, 5 793 versions, 0 retries | runbook g |
| Full feed details walk (estimate at 5 rps) | about 100 min/day | ADR-0009 |
| Warehouse after backfill | 8 853 versions, 8 844 tenders, 8 175 contracts | data_model.md |
| Tests | 136 dbt data tests + 6 unit tests, 150 pytest | README |
| Clean clone to dashboard-ready marts | see README Quickstart | README |
| Bytes saved by partitioning | 35–36 % fewer bytes processed for a one-month query; billed bytes unchanged (10 MiB minimum per query) | ADR-0005 |
| Cost | $0 | docs/cost.md |

## If asked "what would you do next"

Turn on the BigQuery load in Airflow: the DAG already has the task (`WAREHOUSE_TARGETS=duckdb,bigquery`),
but the containers have no Google credentials yet, so `make load-bq` runs by hand. Then a scheduled CI
job that refreshes the dashboard export; normalising look-alike letters in buyer names (runbook I6).
