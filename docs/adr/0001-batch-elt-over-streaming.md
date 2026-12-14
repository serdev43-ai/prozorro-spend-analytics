# ADR-0001: Batch ELT over streaming

- Status: accepted
- Date: 2026-12-14
- Deciders: Serhij Antonyuk

## Context and problem statement

The consumer reads monthly and yearly figures: who buys, from whom, how competitively. The
source is a change feed (`GET /tenders?offset=…`) that lists each tender once, at its latest
`dateModified`. Reaching the head returns an empty page, and the polite way to continue is to poll
again after minutes, not seconds. NBU publishes one rate set per day. Is a streaming pipeline
worth it?

## Considered options

1. Streaming: a long-running feed follower with a queue (Pub/Sub, Kafka) and continuous loads.
2. Batch ELT on daily data intervals: land raw JSON, load it, transform in the warehouse with dbt.

## Decision outcome

Chosen option: "Batch ELT on daily data intervals", because nothing in the questions needs
less than a day of latency, and a daily window is the unit that makes re-runs, backfills and
reconciliation simple (ADR-0002, ADR-0008).

### Consequences

- Good: one window = one bronze partition = one warehouse partition, so a re-run is idempotent.
  Airflow catchup and backfill come for free. The BigQuery Sandbox only allows load jobs, and that
  fits batch (ADR-0003).
- Good: transformations run where the data is (dbt on DuckDB or BigQuery), so the logic is SQL with
  tests, not code in a consumer.
- Bad: the dashboard is up to a day old (Pipeline health shows the exact lag).
- Bad: versions that change twice within a polling gap are seen only once. This is the source's
  limit, not batch's: a streaming follower polling every 5 minutes would miss them as well.

## Evidence

- 22 days of 2 % sample ingested in 42 min through Airflow; a weekday window takes 94–226 s
  (docs/runbook.md, drill g).
- Head of the feed = empty `data` with `next_page` (docs/sources.md, checked 2026-12-13).
