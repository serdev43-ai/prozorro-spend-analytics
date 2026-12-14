# At 100x

Today: a 2 % sample, about 400 tender versions per weekday, a 94–226 s ingest window, a 71 MB
DuckDB file (docs/runbook.md, docs/cost.md). "100x" is roughly the full feed (30 000 versions a
day, so 50x) plus history and more consumers. The estimates below are arithmetic on those
measurements, not benchmarks.

## What breaks first, in order

1. **The details walk.** One polite client at ≤ 5 rps fetches about 18 000 details an hour. The
   full feed (30 000 a day) needs about 100 min a day (ADR-0009). That is fine for one day; a year
   of history is about 25 days of wall time.
   - Shard windows by date range across workers, with a shared rate budget agreed with the API
     owner (the `prozorro_api` pool becomes N slots with N clients at 5/N rps each, never more in
     total). Bulk history from Prozorro's open-data dumps instead of the API, if they cover it.
   - Keep the deterministic sample for development; full scope only in prod.
2. **Local bronze.** About 150 MB a day (5 KB a version) is 55 GB a year: one laptop is no longer
   the durable source of truth.
   - Object storage (GCS/S3) with the same `modified_date=` layout and manifests, lifecycle rules
     (Nearline/Glacier after 90 days), and versioning instead of local atomic renames.
3. **BigQuery Sandbox.** 10 GiB of storage and the 60-day expiry do not hold a full year.
   - Billing account with budget alerts and `maximum_bytes_billed` on every job.
   - Time-unit partitioning on the date columns (the Sandbox forced integer ranges, ADR-0005)
     with partition expiry where history is not needed.
   - `incremental` models with `insert_overwrite` per partition and real `dbt snapshot`s instead of
     rebuilding SCD2 from all history every run (ADR-0003 explains why the Sandbox forbids them).
4. **Airflow LocalExecutor on one machine.** Fine for 3 DAGs. More sources and parallel shards need
   the Celery or Kubernetes executor, or a managed service (Composer, MWAA, Astronomer). Each
   asset event queues one downstream run; at higher rates, batch them (one load per N events or a
   timetable) instead of 54 runs per backfill (runbook g).
5. **DuckDB dev warehouse.** One writer process (runbook I2). It stays the dev and CI engine; prod
   moves fully to BigQuery (or MotherDuck for a shared DuckDB).

## What stays the same

- The bronze contract (`tender_id`, `date_modified`, union-then-truncate) and the per-partition
  WRITE_TRUNCATE load: they are independent of volume (ADR-0002).
- The data contract and quarantine, with a schema registry (versions in a central store and checks
  in CI) instead of YAML files when several teams consume the data.
- dbt models: the same SQL. Only materializations change on a billing account.

## Cost guardrails at that scale

- `maximum_bytes_billed` per job and per dbt target; on-demand pricing at first, reservations
  only once the slot usage is steady and measured.
- Cluster keys that match dashboard filters (method, region, CPV division), and aggregates for
  the dashboard so it never scans facts.
- Storage: long-term storage pricing applies automatically to partitions not modified for 90 days.
