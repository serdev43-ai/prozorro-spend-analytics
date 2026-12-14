# ADR-0008: Orchestration with Apache Airflow 3.4

- Status: accepted (finalised in phase 5, 2026-12-14)
- Date: 2026-12-13

## Context and problem statement

Ingestion is a daily, data-interval-driven batch with backfills, a politeness limit on the Prozorro API and a dbt step that must run after both sources land. Airflow is the most demanded orchestrator in the vacancy research (16/32 UA, 14/24 international).

## Considered options

1. Airflow 3.4.1 (latest stable, released 2026-12)
2. Airflow 2.x (older tutorials, Datasets instead of Assets)
3. Dagster / Prefect (used in project 4 instead)

## Decision outcome

Chosen: **Airflow 3.4.1** with `LocalExecutor` and a Postgres metadata DB.

- The official `docker-compose.yaml` for 3.4.1 is published (checked 2026-12-13, 337 lines, CeleryExecutor + Redis by default). We trim it to LocalExecutor without Redis/worker/flower, which brings the stack to api-server, scheduler, dag-processor, triggerer and Postgres — fits in ~4 GB.
- Image `apache/airflow:3.4.1-python3.12` exists on Docker Hub; constraints file `constraints-3.4.1/constraints-3.12.txt` exists and already pins compatible `duckdb==2.0.1`, `pydantic==2.14.4`, `structlog`, `typer`, `tenacity==9.1.4`, `httpx==0.28.1`, `pyarrow==25.0.1`, `google-cloud-bigquery==3.47.1`. The project's dependency ranges are set to accept these pins, so `psa` installs into the Airflow environment under the constraints file.
- dbt goes into a separate virtualenv inside the image (it pins its own protobuf/google libs); DAGs call it through `BashOperator`.
- Assets (Airflow 3 name for Datasets) trigger `warehouse_load` after both ingestion DAGs.

### Consequences

- Good: current API (Assets, `airflow backfill create`), long support window.
- Bad: fewer tutorials than 2.x; SLA misses were removed in 3.x, freshness is handled by dbt source freshness + alerts instead.

## Implementation (phase 5, verified 2026-12-14)

- Services: postgres 16, airflow-init (migrations, admin user, pools), api-server, scheduler,
  dag-processor. Triggerer removed: no deferrable operators or asset watchers.
- Pools: `prozorro_api` (1 slot) for API politeness, `duckdb_writer` (1 slot) for every task that
  opens the DuckDB file. DuckDB allows one writing process, and a read-only open in another process
  also fails while the write lock is held (observed, see below).
- dbt runs from its own venv (`/opt/airflow/dbt-venv`) via `BashOperator`, one task per dbt command.
  astronomer-cosmos (a task per model) was considered: nicer UI and per-model retries, but an extra
  dependency set to keep compatible with the Airflow constraints, and a `dbt build` already gives the
  circuit-breaker behaviour. Kept as the documented alternative.
- Asset chain: `prozorro_ingest.validate_drift` → `bronze://prozorro/tenders`,
  `nbu_fx_ingest.ingest_rates` → `bronze://nbu/fx_rates`; `warehouse_load` runs on either
  (`|`) and emits `warehouse://psa/raw`; `dbt_build` runs on that and emits `warehouse://psa/marts`.

### Things Airflow 3.4 did differently from the plan (found on the first real catchup)

1. **`schedule="@daily"` has an empty data interval.** Airflow 3 sets
   `[scheduler] create_cron_data_intervals = False` (confirmed in the container: `False`), so cron
   strings become `CronTriggerTimetable` with `data_interval_start == data_interval_end`. The first
   catchup failed in our own guard: `ValueError: empty data interval 2026-12-10 00:00:00+00:00..
   2026-12-10 00:00:00+00:00`. Fix: `CronDataIntervalTimetable("0 0 * * *", timezone="UTC")`; a DAG
   test asserts that a daily run covers one full day. With it, run id `scheduled__2026-12-11...`
   has logical date 2026-12-10 and covers 2026-12-10 00:00 → 2026-12-11 00:00.
2. **Manual runs have no logical date**, hence no data interval in the context
   (`KeyError: 'data_interval_start'`). Ranged manual runs pass `start`/`end` params; a manual run
   without them fails with an explicit message.
3. **AND of two assets stalls catchup.** NBU finished four missed days in 6 s, Prozorro took 10 min;
   with `prozorro & nbu` only one `warehouse_load` ran and later Prozorro days would wait for the
   next NBU event. Switched to `|`; loads are changed-only and idempotent.
4. **Contracts were not in the wheel**: the installed package looked for `contracts/` next to the
   repo (`FileNotFoundError`). The YAML contracts now ship as `psa/_contracts` in the wheel.
5. **DuckDB lock**: `notify_success` (read-only) and `ingest_artifacts` (write) ran at the same time:
   `Could not set lock on file ".../psa.duckdb": Conflicting lock is held`. Both are in the
   `duckdb_writer` pool now and run in sequence.
6. `airflow backfill create --to-date` is inclusive of logical dates; `make airflow-backfill` keeps
   `END` exclusive like the rest of the project and passes `END - 1 day`.
7. **A backfill runs 10 DAG runs at once** (Airflow 3 default `max_active_runs` for backfills),
   not the DAG's own `max_active_runs`. The `prozorro_api` pool (1 slot) still kept one window on
   the API; the other runs sat in `running` with a queued task.
8. **Reconcile raced the backfill.** Each finished day emitted an asset event, so `warehouse_load`
   ran while later days were still being published. `reconcile` compared all of bronze with raw and
   failed on days the load had not seen (2026-11-16..18). It now checks only the partitions that
   its own `load_duckdb` considered. Later days belong to the run their own event triggers.
9. **`dbt source freshness` takes the DuckDB lock too.** It failed while the loader was writing and
   is now in the `duckdb_writer` pool, like every task that opens the file. An ad-hoc read from the
   host during a run caused the same failure: read a copy of the file instead (runbook).

### Evidence (2026-12-14, 2 % sample, PSA_DAG_START_DATE=2026-12-10)

| Check | Result |
|---|---|
| `make up` | all services healthy, 4 DAGs, `airflow dags list-import-errors`: "No data found" |
| Catchup | nbu 4 runs (6 s total), prozorro 4 runs (Dec 10–13), warehouse_load and dbt_build green; dbt in Airflow: PASS=174 WARN=1 ERROR=0 |
| Re-ingest of completed days | bronze sha256 for 2026-12-10/11/12 identical to the CLI backfill of the previous day (`d201cc91…`, `a7d9bbbd…`, `8f75d065…`); manifests not rewritten |
| `make airflow-backfill START=2026-12-12 END=2026-12-14` (reprocess completed) | attempt 2 of both days, 0 fetched, 0 partitions changed |
| `make trigger-range START=2026-12-11 END=2026-12-13 MAX=50` | 2 windows with run ids `manual__…__2026-12-11/12`, 0 fetched, hashes unchanged |
| Mart counts after 4 consecutive dbt_build runs | identical: fct_tenders 3 051, fct_contracts 2 677, dim_buyer 2 471, dim_supplier 2 508 |
| Scheduler killed 12 s into `ingest_window` (`docker compose kill airflow-scheduler`), restarted 20 s later | 16 s after start: "Reset the following 1 orphaned TaskInstances"; attempt 2 succeeded, partition hash unchanged |
| Failure alert without Telegram config | `alert_not_sent_no_telegram_config` with the rendered message (dag, task, run, try, error) in the task log |

The feed itself showed why bronze never overwrites blindly: the same day 2026-12-11 listed 31 034
versions on 2026-12-13 and 28 832 on 2026-12-14 (later edits moved tenders out of the day), while
the bronze partition kept all 653 sampled versions.
