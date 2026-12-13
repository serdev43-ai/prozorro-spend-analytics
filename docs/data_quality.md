# Data quality

Checks run at four layers. Each layer stops bad data before the next one sees it, and every result is
stored so that failures can be trended (`ops.dq_results`, `ops.dbt_runs`).

| Layer | Check | Where | On failure | Severity |
|---|---|---|---|---|
| Ingestion | Per-record contract validation (ODCS v3.2.0 + Pydantic, `contracts/prozorro_tender.v2.yaml`) | `psa.contracts.validate` | record → `data/quarantine/`, run continues | per record |
| Ingestion | Quarantine share ≤ 1 % of a window | `enforce_threshold` | run fails **before** the bronze write; Airflow task fails, alert | error |
| Ingestion | Schema drift (new fields, missing required, type changes, unknown enum values) | `psa.contracts.drift` → `raw.schema_drift_log` | logged + WARN log line; new fields never break a run | warn |
| Bronze → raw | Row count per partition equals the bronze manifest; raw loaded from the current bronze file; no raw partition without bronze | `psa dq reconcile` → `ops.dq_results` | CLI exits 1; DAG task fails | error |
| Raw | Source freshness (tenders warn 26 h / error 50 h, NBU warn 50 h / error 74 h), `not_null` keys | dbt sources | `dbt source freshness` / `dbt build` | warn / error |
| Staging | PKs, accepted values, FX rate > 0, ops drift-log grain | dbt generic tests | downstream models skipped | error (status lists: warn) |
| Intermediate | SCD2 version grain, FX spine grain, as-of rate date ≤ day, valid bids ≥ 0 | dbt generic tests | downstream skipped | error |
| Marts | PK on every mart, relationships fact → dim, measures ≥ 0, savings within [-1, 1], HHI in [0, 10 000], `valid_to > valid_from`, one current row per natural key, no personal identifiers | dbt generic + singular | marts not published | error (ranges: warn) |
| Marts | Unknown-member share ≤ 0.5 %, FX rate band (USD/EUR 20–80/90 UAH), savings outliers listed | dbt singular | alert only | warn |
| Marts | Reconciliation: raw ↔ staging versions and tenders; staging ↔ `fct_contracts` count and amount per currency and month | `dbt/tests/reconciliation/` (tag `reconciliation`) | marts not published | error |
| Logic | Unit tests with hand-computed expectations: SCD2 collapse, as-of FX over a weekend, HHI, single-bid flag, savings rules incl. VAT basis | `*_unit_tests.yml`, `make dbt-unit` | CI fails | error |
| Snapshot equivalence | History-derived SCD2 equals day-by-day `dbt snapshot` replay (DuckDB) | `assert_scd2_matches_snapshot` (CI only) | CI fails | error |

## Severity policy

- **error** = the data is wrong in a way a reader would act on (duplicate keys, broken joins,
  negative money, dates in the future, reconciliation gaps). It blocks publishing.
- **warn** = suspicious but plausible, or informative (status values not yet in the accepted list,
  FX band, a few unknown-member rows, savings outliers). It alerts, the marts are still published.
- Defaults live in `dbt/dbt_project.yml` (`+severity: error`); individual tests opt into
  `severity: warn` with a comment saying why.

### The circuit breaker

`dbt build` runs each model's tests right after the model and **skips every downstream node when an
error-level test fails**. A broken staging model therefore never reaches the marts: the dashboard
keeps showing the last good tables instead of wrong numbers. `make dq-demo-fail` shows it (below).

## Counts (from `dbt parse`, 2026-12-13)

126 data tests (125 plus the SCD2 snapshot-equivalence test, which is enabled only for the snapshot
replay in CI) and 5 unit tests:

| Test type | Count |
|---|---|
| not_null | 34 |
| unique_combination_of_columns (dbt_utils) | 32 |
| unique | 15 |
| relationships | 14 |
| expression_is_true (dbt_utils) | 9 |
| accepted_values | 8 |
| accepted_range (dbt_utils) | 5 |
| singular | 7 (incl. SCD2 equivalence) |
| reconciliation (singular, tagged) | 2 |
| unit tests | 5 |

Severity: 114 error, 11 warn (without the CI-only equivalence test).

## Results on real data

Dev warehouse, 2 % deterministic sample of tenders modified 2026-12-06..12 (3 016 versions), built
2026-12-13:

- `dbt build --target dev`: PASS=174, WARN=1, ERROR=0. The warning is `assert_savings_outliers`,
  listing 3 `reporting` tenders whose contract is 96–99.5 % below the expected value. That is a
  review list, not a defect.
- `psa dq reconcile`: 708 checks (354 partitions × 2), 0 failures.
- `ops.dbt_runs` after `psa ops ingest-dbt-artifacts`: 124 tests pass, 1 warn, 5 unit tests pass.

Two real defects were found by these checks while building the project:

1. The quarantine threshold stopped the 2026-12-08 backfill: `reporting` tenders legitimately have
   no `value`, the contract was wrong (ADR-0011).
2. A test review of the first dev savings numbers (-2.9 %) showed contract amounts include VAT while
   many expected values do not; savings are now computed on the same VAT basis (ADR-0010).

## `make dq-demo-fail`

It corrupts a copy of the CI fixture warehouse in three rounds and checks that the expected test
catches each defect. Then it deletes the copy; the clean warehouse is never modified. Output of the
run on 2026-12-13:

```
== round 1: source-level defect: the circuit breaker keeps the marts unchanged
raw row without a tender_id (broken projection)         source_not_null_raw_prozorro_tenders_tender_id                 fail (1 rows) OK
                                                        downstream nodes skipped: 126 (marts: 15)
== round 2: mart-level defect on tenders
negative expected value (sign error in the source)      dbt_utils_expression_is_true_fct_tenders_expected_value_uah___0 fail (1 rows) OK
                                                        downstream nodes skipped: 42 (marts: 11)
== round 3: contract and FX defects, plus a raw partition lost after load
contract dates five years ahead (timezone/parsing bug)  assert_contract_dates_not_in_future                            fail (20 rows) OK
USD rate per 100 units instead of per unit              assert_fx_rates_within_plausible_band                          warn (1 rows) OK
                                                        downstream nodes skipped: 12 (marts: 4)
raw partition lost after load                           psa dq reconcile: bronze_vs_raw_row_count                      exit 1 OK
RESULT: every planted defect was caught
```

## Who is alerted

Airflow `on_failure_callback` sends a Telegram message for failed tasks: ingestion threshold, reconcile,
error-level dbt tests (Phase 5). Warn-level results reach the ops marts and the dashboard's
"Pipeline health" page; nobody is paged for them.

## Not done (and why)

Soda Core / Great Expectations were optional. dbt tests plus the reconcile command already cover
row-count and null checks. A row-count anomaly check against the 7-day average is computed from
`ops.ingest_runs` in the ops marts instead of adding another tool.
