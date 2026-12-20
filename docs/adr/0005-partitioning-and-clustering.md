# ADR-0005: Integer-range partitioning and clustering on BigQuery

- Status: accepted; measured on the Sandbox on 2026-12-20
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

## Measurements (2026-12-20, `scripts/bq_partition_measurements.py`)

Data: the 2 % sample after loading 2026-11-14..12-19. `fct_tenders` 11 398 rows / 4.5 MB in 2
non-empty partitions (202611, 202612); `fct_contracts` 10 692 rows / 4.2 MB in 4 (202609..202612).
Each query ran against the prod table and two CTAS copies (partitioned only; plain), with the
cache off. "Processed" is `total_bytes_processed` of the real job; the dry-run estimate was the
same within 40 bytes.

| Query (month 202612) | Partitioned + clustered | Partitioned only | Plain | Billed, every variant |
|---|---|---|---|---|
| q1 contracted value, active contracts, one month | 218 388 | 218 388 | 343 087 | 10 485 760 |
| q2 non-competitive share, one month | 145 158 | 145 158 | 222 753 | 10 485 760 |
| q3 one method (`aboveThreshold`) in one month, by CPV division | 237 313 | 237 353 | 366 557 | 10 485 760 |
| q4 whole table, no filter | 318 949 | 318 949 | 318 949 | 10 485 760 |

What this shows, and what it does not:
- Partition pruning works: one month of two reads 35–36 % fewer bytes (q1–q3), and a query without
  a partition filter reads everything (q4). The saving grows with history: a dashboard month out of
  N months reads about 1/N of a fact table.
- Clustering made no measurable difference at this size (40 bytes on q3). The tables are a few MB,
  far below the size where BigQuery can skip clustered blocks; it is kept for the full-feed and
  multi-year case, where it costs nothing to declare.
- Billing is flat: BigQuery bills at least 10 MiB per query, so at the 2 % sample every query costs
  the same against the 1 TiB monthly quota. Partitioning matters for quota only once a scanned
  partition exceeds 10 MiB (about 25× the current fact size).
