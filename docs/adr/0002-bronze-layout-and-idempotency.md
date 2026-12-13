# ADR-0002: Bronze layout and idempotency ("union-then-truncate")

- Status: accepted
- Date: 2026-12-13

## Context and problem statement

The Prozorro feed shows each tender once, at its **latest** `dateModified`. Re-fetching an old
window therefore returns fewer versions than a live run captured: a blind partition overwrite
would delete history. Re-runs (Airflow retries, backfills) must still be safe and deterministic.

## Decision outcome

- Partition key `modified_date` = UTC date of the version's `dateModified`; row key
  `(tender_id, date_modified)`. NBU uses `rate_date` / `(rate_date, currency_code)`.
- Path: `data/bronze/<source>/<table>/<partition_col>=YYYY-MM-DD/part-<hash>.parquet` +
  `_manifest.json` (files, row count, min/max event time, sha256, run id).
- **Union-then-truncate** per touched partition: read existing rows → union new rows → dedup on the
  key keeping the latest `_ingested_at` → sort by key → write a temp file → `os.replace`. If the
  result equals the stored table, nothing is written (file and manifest hashes stay identical).
- Versions already present are **not re-downloaded** (the selector skips known `(id, dateModified)`),
  which keeps re-runs cheap and makes "same input → same bytes" hold.
- One consolidated file per partition. The file name is
  `sha256("<partition_col>=<date>|<contract_version>")[:12]` instead of the window bounds proposed
  in the original plan, because a partition can be touched by several windows (late updates,
  detail newer than the feed listing).
- Every row carries `_ingested_at, _run_id, _source_url, _http_status, _payload_sha256,
  _contract_version, _extractor_version`. The full JSON is kept in `payload` (zstd); the warehouse
  receives the contract projection only (ADR-0004).

### Consequences

- Good: re-running any window is a no-op; crash mid-window leaves the old file (atomic rename);
  late updates land in later partitions without touching old ones.
- Bad: rewriting a whole partition per batch costs O(partition) I/O; fine at ~8 KB/version, revisit
  at 100x (object storage + table format, see scaling_100x.md).

## Evidence

- `tests/unit/test_bronze_writer.py`: byte-identical rewrite, history kept on a re-fetch with fewer
  versions, late update in a later partition, latest ingestion wins on duplicates, no temp files.
- `tests/integration/test_ingest_pipeline.py`: re-run fetches 0 details and leaves hashes unchanged;
  crash after N fetches + re-run equals a clean run.
- Real run 2026-12-13: second `psa ingest prozorro --start 2026-12-11 --end 2026-12-12 --sample-pct 0.5`
  fetched 0 details; partition sha256 `5e460ee5fa5696f9…` unchanged.
