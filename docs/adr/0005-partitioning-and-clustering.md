# ADR-0005: Integer-range partitioning and clustering on BigQuery

- Status: accepted; byte measurements pending the Sandbox project
- Date: 2026-12-14

## Context

The Sandbox expires time-unit partitions 60 days after their partition date (ADR-0003). Our data is
keyed by dates that are often older than that. Queries in the dashboard filter by month and by
procurement method, CPV division and region.

## Decision

| Table | Partition column | Range | Cluster by |
|---|---|---|---|
| `raw.prozorro_tenders` | `modified_day_num` = days since 2015-01-01 | 0–9000, interval 1 (to 2039-08-22) | procurement_method_type, status, buyer_id |
| `raw.nbu_fx_rates` | `rate_day_num` | 0–9000, interval 1 | currency_code |
| `marts.fct_tenders` | `tender_year_month` (yyyymm) | 201501–203001, interval 1 | procurement_method_type, region_code, cpv_division |
| `marts.fct_contracts` | `signed_year_month` (yyyymm) | 201501–203001, interval 1 | cpv_division, supplier_sk, buyer_sk |

- Raw uses a day number because loads replace one bronze day at a time (`table$<day_num>`).
- Facts use `yyyymm`. Dashboard filters are monthly, and the 1 500-wide range has fewer than
  200 real values (13–99 per year are empty buckets, which cost nothing). Both stay under the
  10 000-partition limit.
- Aggregates and dimensions are small and stay unpartitioned. Partitioning them would only add
  metadata.
- The configs are conditional on `target.type == 'bigquery'`, so DuckDB ignores them.

## Measurements: NOT RUN YET

Three dashboard queries, as dry runs (bytes processed) with and without a partition filter, and on
clustered vs unclustered copies. Results go here and in docs/cost.md.
