# Runbook

Everything here was observed on this project's own runs; timestamps are UTC. Commands assume the
repository root and, for Airflow, `export AIRFLOW_UID=$(id -u)`.

## Alerts catalog

| Alert / signal | Meaning | First check | Fix |
|---|---|---|---|
| 🔴 `prozorro_ingest.ingest_window failed` | Feed walk or details failed after retries (HTTP storm, circuit breaker, crash) | Task log: last `http_retry` lines, `circuit_open`, exception | Re-run the window (clear the task). Bronze is untouched by a failed run (atomic publish), so a re-run is safe. |
| 🔴 `QuarantineThresholdExceeded` | > 1 % of records in a window break the data contract | `data/quarantine/…/<run>.parquet`, column `reason`; `raw.schema_drift_log` | Decide: a source change (new contract version, ADR) or a bug (fix the projection). Then re-run the window. |
| 🟠 quarantine below threshold (no alert, `quarantined > 0` in `ops_ingest_runs_daily`) | Single records break the contract | Same as above | Usually a contract gap; see incident I5. |
| 🔴 `warehouse_load.reconcile failed` | Raw differs from bronze for a partition the load considered | `ops.dq_results where status = 'fail'` | `psa load duckdb --start D --end D+1` for the partition, then `psa dq reconcile`. |
| 🔴 `dbt_build.dbt_build failed` | An error-severity test failed; downstream models were skipped (circuit breaker) | `dbt/target/run_results.json`, or `ops.dbt_runs` / `marts.ops_dbt_test_trend` | Fix data or model; `dbt build` again. Warn-severity tests never fail the DAG. |
| 🔴/🟠 `freshness: N table(s) late` | `ops_freshness` past warn/error hours | Airflow: are the ingestion DAGs paused or failing? | Unpause / fix ingestion; catchup fills the gap. |
| `IOException … Could not set lock on file psa.duckdb` | Two processes opened the DuckDB file | Which task and which other process (the message names the PID) | Every DuckDB task must be in pool `duckdb_writer`; ad-hoc queries: copy the file first (incident I3). |
| `alert_not_sent_no_telegram_config` in a task log | Alert rendered but no Telegram bot configured | — | Set `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`. |

## Standard operations

### Backfill a range
- Airflow (preferred, keeps run history):
  ```bash
  make airflow-backfill START=2026-11-14 END=2026-12-06
  ```
  `END` is exclusive; the target passes `END − 1 day` to `airflow backfill create --to-date`, which
  is inclusive. Airflow 3 runs up to 10 backfill runs at once; the `prozorro_api` pool keeps one
  window on the API at a time.
- Without Airflow: `psa backfill --start 2026-11-14 --end 2026-12-06`.
- A manual ranged run: `make trigger-range START=… END=… [MAX=N]` (params `start`/`end`).

### Re-run one window
Clear `ingest_window` for the run in the UI, or `psa ingest prozorro --start D --end D+1`. Known
versions are skipped, so a re-run only fetches what is missing.

### Rehydrate BigQuery after Sandbox expiration
`make bq-rehydrate [START=… END=…]`. A plain `make load-bq` also reloads a table that disappeared,
because the loader drops its ledger entries for missing tables (ADR-0003).

### Contract bump
1. `uv run python scripts/gen_contract.py data/bronze/prozorro/tenders > contracts/prozorro_tender.vN.yaml`
2. Review the diff, adjust `REQUIRED` / `OPAQUE` in the script if needed, and write an ADR with the evidence.
3. Point `CONTRACT_VERSION` in `psa/sources/prozorro/models.py` to it.
4. Re-run the failed windows.

### Rotate keys and secrets
- `PII_SALT`: generate with `openssl rand -hex 32`. Rotating it changes every pseudonym; rebuild
  all marts (`dbt build`), then re-export the dashboard. Prod targets refuse a salt shorter than
  32 characters.
- `FERNET_KEY` / `AIRFLOW__API_AUTH__JWT_SECRET`: change in `.env`, then `make down && make up`.
- GitHub Actions to GCP uses Workload Identity Federation; there is no key to rotate.

### Switch prod to MotherDuck
Set `MOTHERDUCK_TOKEN`, then `dbt build --target prod_md` after loading raw there. Not exercised:
no MotherDuck account was set up (ADR-0003, decision 7).

## Incident write-ups

Real incidents (I1–I7) and drills (a–g, from `scripts/faults.py` and Airflow runs). Drills ran on
2026-12-14 against the live API with a cap of 40 details on the window 2026-12-09, each in its own
directory under `data/drills/`, sequentially and at ≤ 5 rps.

### I1. Contract too strict: `reporting` tenders without `value` (2026-12-13)
- **Detected:** `QuarantineThresholdExceeded: 7/561 records quarantined (1.25% > 1.00%); first
  reason: value: missing` on the 2026-12-08 window.
- **Cause:** direct-award reports may omit the top-level `value`; contract v1 required it.
- **Fix:** contract v2 with `value` optional (ADR-0011), re-run of the window.
- **Learned:** a contract generated from 18 fixtures misses rare shapes. The threshold stopped
  the batch before bronze, and the quarantine file was enough to diagnose it.

### I2. DuckDB lock conflicts (2026-12-14)
- **Detected:** `Could not set lock on file ".../psa.duckdb": Conflicting lock is held` in
  `notify_success`, then in `dbt_source_freshness`, and once in `reconcile` while a read-only query
  ran from the host.
- **Cause:** DuckDB allows one writer process, and a read-only connection from another process
  conflicts with it as well.
- **Fix:** every task that opens the file is in pool `duckdb_writer` (1 slot). For ad-hoc analysis,
  copy the file first: `cp data/warehouse/psa.duckdb /tmp/psa_copy.duckdb && duckdb -readonly /tmp/psa_copy.duckdb`.
  `scripts/dashboard_spot_checks.py` does the same.

### I3. Reconcile raced the backfill (2026-12-14)
- **Detected:** `warehouse_load.reconcile` failed for 2026-11-16..18 while the backfill was running.
- **Cause:** new bronze days were published between `load_duckdb` and `reconcile`, and reconcile
  compared all of bronze with raw.
- **Fix:** reconcile checks only the partitions its load considered (ADR-0008 #8). The runs
  that had failed on the old image were left failed; the next asset-triggered run loaded everything.

### I4. One record with `value` but no `value.amount` (backfill, 2026-11-30)
- **Detected:** `quarantined = 1` for the window 2026-11-30 (below the 1 % threshold, so the run
  succeeded).
- **Record:** tender `a753bc1dae834b8fb5f2a016c39a8df9`, `requestForProposal`, `complete`,
  `value = {currency: UAH, valueAddedTaxIncluded: false}` without `amount`.
- **Status:** open. One case in 5 794 sampled versions. If it recurs, contract v3 makes
  `value.amount` optional; the tender is then excluded from savings like `reporting` tenders.

### I5. A retry overwrote the run record of the attempt that did the work (2026-12-14)
- **Detected:** the Pipeline health page showed 0 rows for the Prozorro window 2026-12-13, while
  bronze has 44 versions modified that day.
- **Cause:** attempt 1 of `scheduled__2026-12-14` wrote 44 rows and was then killed (drill b);
  attempt 2 found the 44 versions known and wrote 0. Both used the same run id, so attempt 2's
  `ops/ingest_runs` file replaced attempt 1's. The Airflow log of attempt 1 still has
  `fetched: 44, rows_written: 44`.
- **Fix:** run ids carry `__try<N>` from the second attempt on, in both ingest DAGs. The lost record
  is not reconstructed by hand, so the page keeps showing 0 for that window.

### I6. Buyer names flap between look-alike alphabets (found in drill d)
- 26 buyers have more than one SCD2 version. Example: `UA-EDR:00135390` changes between a name typed
  with Latin look-alike letters ("УКPНAФТА") and the Cyrillic spelling, and between regions. The
  buyer attributes come from each tender's own `procuringEntity`, so data-entry variants become
  versions. The dashboard shows the current version; normalising look-alikes is a possible
  staging rule, not done yet.

### I7. Individuals' tax numbers reached the marts (2026-12-14) — privacy
- **Detected:** the first `psa export-marts` after the backfill failed in its privacy guard:
  `supplier_key: 73 values contain a 10-digit number`. Of those, 50 were false positives (hex
  pseudonyms that happen to contain ten digits in a row). The rest were real: identifiers such as
  `" 1234567890"`, `"1234567890\t"`, `` "`1234567890" ``, passport numbers (`"АВ123456"`), 9/11/12-digit
  ids, and 10-digit ids under `UA-FIN`. The rule `scheme = 'UA-EDR' and id ~ '^[0-9]{10}$'` missed
  them, so 57 `dim_supplier` versions (55 under UA-EDR, 2 under UA-FIN) kept an id that is not an
  EDRPOU, with their names, in `dim_supplier` and the aggregates.
- **Fix:** ids are normalised (upper case, letters and digits only) before any rule. Under UA-EDR
  only 5–8 digits counts as an EDRPOU (padded to 8); every other UA-EDR id and any 10-digit id
  is pseudonymised, with the hash over the normalised id. A dbt unit test pins these shapes, and a
  mutation that drops the normalisation fails it. The export guard blanks exact pseudonym tokens and
  also requires every `UA-EDR:` key to be 8 digits.
- **Exposure:** none outside this machine. The local warehouse had the data, nothing was exported
  or published, and the marts were rebuilt.
- **Learned:** the export guard was the last line and it worked. A privacy rule must be
  "public only if it matches the public shape", not "private if it matches the private shape".

### I8. Four nights of missed ingestion while the laptop slept (2026-12-15..18)
- **Detected:** 2026-12-19, while preparing the BigQuery load: `prozorro_ingest` and
  `nbu_fx_ingest` runs for the windows 2026-12-14..17 were `failed`. Every attempt (00:00, 00:04,
  00:12 and 00:25 UTC) failed with `[Errno -2] Name or service not known`: the scheduler runs on a
  laptop, and at 02:00 Kyiv time the machine had no network. The 3 retries (2, 4, 8 min) all fell
  inside the same night. No alert reached anyone because Telegram is not configured.
- **Recovery:** `airflow tasks clear <dag> -s 2026-12-14 -e 2026-12-17T23:59:59 --only-failed -y`
  for both DAGs. Prozorro windows wrote 503, 516, 632 and 704 versions (0 quarantined), NBU 2 rows
  each; 6 `warehouse_load` and 6 `dbt_build` runs followed and succeeded. Raw went from 9 522 to
  11 877 tender versions.
- **Noise during recovery:** a Docker Desktop restart made by another tool on the same machine
  interrupted one attempt (`OSError: [Errno 5] Input/output error` reading pandas inside the
  container) and restarted the containers; Airflow reset the orphaned task and the next attempt
  succeeded, as in drill b.
- **Fix:** the ingestion DAGs use `INGEST_DEFAULT_ARGS` (dags/_common.py): 8 retries from 5 min
  doubling to a 4 h cap, at least 13 h in total, so the first retry after the machine wakes up does
  the work. `test_ingestion_dags_catch_up_daily` asserts the span is at least 12 h.
- **Learned:** on a laptop, retries must be sized to outlast sleep, not a flaky request. Alerts are
  the other half: without `TELEGRAM_BOT_TOKEN` a failure is only visible in the UI.

### a. HTTP storm (429, 500 and timeouts on about 35 % of requests)
- `scripts/faults.py storm`: retries with backoff absorbed 20 failures, but one detail request
  (`6af69016…`) failed all 6 attempts: `RetryableHTTPError: HTTP 429`. The run raised and
  published nothing. A re-run without faults wrote the 40 versions.
- **Arithmetic:** at 35 % per attempt, 0.35⁶ ≈ 0.18 % of requests exhaust 6 attempts, so a weekday
  window of about 400 details fails about half the time in a storm that strong. Airflow task
  retries (3, exponential from 2 min) are the second line; raise `PROZORRO_MAX_RETRIES` only if the API itself
  degrades like this.
- Test: `test_http_storm_is_survived_with_identical_bronze` (fake API, 8 attempts).

### b. Crash in the middle of a window
- `FAULT_KILL_AFTER_N=15`: `InjectedCrash` after 15 details, nothing in bronze. The re-run wrote 40
  versions with the same content as every other drill: md5 of (id, dateModified, payload sha256)
  `69fcbaad…` in storm, kill and dupes.
- Real process kill: the scheduler was killed 12 s into `ingest_window`; 16 s after restart
  Airflow reset the orphaned task, attempt 2 succeeded, and the partition hash was unchanged (ADR-0008).

### c. Schema drift
- `FAULT_DRIFT_RATE=0.5` renames `procurementMethodType` in half the records:
  `QuarantineThresholdExceeded: 17/40 records quarantined (42.50% > 1.00%)`. Nothing reached bronze.
  `schema_drift_log` has `procurementMethodTypeRenamed` as `new_field` (17) and
  `procurementMethodType` as `missing_required` (17). The quarantine has the 17 payloads.
- Response: see "Contract bump".

### d. Late updates
- Across 2026-12-06..13, 9 of 3 051 tenders had 2 versions. Example: `3b92c9f3…` went from
  `active.tendering` (12-09) to `unsuccessful` (12-13), and `fct_tenders` shows `unsuccessful`.
- The same calendar day 2026-12-11 listed 31 034 versions on 12-13 and 28 832 on 12-14 (later edits
  move tenders out of the day). Bronze never shrinks; it unions, then dedups.

### e. Duplicate feed pages
- `FAULT_DUPLICATE_PAGES=1` serves every page twice: 40 versions written, the same content hash as
  a clean run.

### f. BigQuery Sandbox expiration and rehydrate
- Not run: it needs the GCP Sandbox project (ADR-0003). Procedure: `make bq-rehydrate`. The loader
  drops ledger rows for missing tables, so a plain `make load-bq` reloads as well.

### g. Backfill of 22 days through Airflow (2026-12-14)
- `make airflow-backfill START=2026-11-14 END=2026-12-06` at 14:41:13 UTC. The last ingest window
  finished at 15:23:09, so 22 Prozorro and 22 NBU windows took 42 min. One Prozorro window ran at
  a time (pool), and 10 backfill runs were active at once.
- Prozorro: 305 000 feed items walked, 5 794 sampled details, 5 793 rows written (1 quarantined,
  I4), 0 retries, 0 not found. Weekdays took 94–226 s (median 158 s); weekend days 9–23 s.
- NBU: 22 windows in 15 s, 0 new rows, because the range was already cached in bronze.
- Each NBU and Prozorro event queued its own `warehouse_load` and `dbt_build` run: 54 load and 52
  dbt runs succeeded by 15:47:54. The 2 failures of each are from before the reconcile fix (I3).
- Before → after (raw versions / tenders / contracts / buyer versions / ingest runs):
  3 060 → 8 853, 3 051 → 8 844, 2 677 → 8 175, 2 471 → 5 890, 26 → 70. Contracted value only rose
  from 3 028 to 3 210 M UAH: December energy contracts (CPV 09) dominate the sum.
- dbt in Airflow after the backfill: PASS=189 WARN=1 (savings outliers) ERROR=0.

## On-call checklist

1. Airflow UI: any red DAG runs? Open the failed task log first.
2. `marts.ops_freshness`: is any table `warn`/`error`?
3. `marts.ops_ingest_runs_daily`: does every day have rows, and are `quarantined` and `details_404` near zero?
4. `marts.ops_dbt_test_trend`: did failures or warnings change since the last build?
5. `ops.dq_results where status = 'fail'`: reconciliation clean?
6. Disk space (Docker images and the build cache grow): `docker system df`.
