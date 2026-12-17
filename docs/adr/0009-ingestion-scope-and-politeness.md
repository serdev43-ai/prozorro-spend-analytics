# ADR-0009: Ingestion scope and politeness

- Status: accepted (owner confirmed the 2 % default on 2026-12-17)
- Date: 2026-12-13

## Context and problem statement

About **30 000 tender versions change per day** (29 757 on 2026-12-10, 31 040 on 2026-12-11, see
sources.md). Full details at the polite 5 req/s take ~100 minutes per day and ~245 MB of bronze per
day; a 60-day history would be ~100 hours of fetching and ~15 GB — too much for a laptop portfolio
and for the 10 GiB BigQuery Sandbox.

## Considered options

1. Everything, capped per window (`PROZORRO_MAX_TENDERS_PER_WINDOW`) — biased: the cap keeps the
   first N items of the day by time.
2. Filter by method type before fetching details (`PROZORRO_METHOD_TYPES`, uses `opt_fields`) —
   biased for the non-competitive share question.
3. **Deterministic sample by tender id** (`PROZORRO_SAMPLE_PCT`): `sha256(id) mod 10 000 < pct × 100`.
   A sampled tender keeps **all** its versions (same id → same decision), so SCD2 and late updates
   stay correct; shares, averages, HHI-by-division trends stay unbiased estimates.

## Decision outcome

Option 3 as default, with options 1 and 2 kept as knobs:

| Mode | Settings | Cost |
|---|---|---|
| Demo / CI | fixtures only | 0 requests |
| Local default | `PROZORRO_SAMPLE_PCT=2` | ~600 details/day ≈ 2 min/day, ~5 MB bronze/day |
| Fuller history | `PROZORRO_SAMPLE_PCT=10` | ~3 000 details/day ≈ 10 min/day, ~25 MB/day |
| Everything | `PROZORRO_SAMPLE_PCT=100` | ~100 min/day, ~245 MB/day |

Politeness: token bucket at `PROZORRO_RPS` (default 5, max 10 enforced by config), one detail worker
by default (max 2), Airflow pool `prozorro_api` with 1 slot and `max_active_runs=1`, head-of-feed
polls no more often than every 5 minutes (daily schedule), retries with exponential backoff + full
jitter, `Retry-After` honoured (capped at 120 s), circuit breaker after 10 consecutive failures,
generic User-Agent without personal data.

### Consequences

- Totals (top buyers by value) describe the sample, not all of Prozorro; the dashboard labels
  them "in sample" and shows the sample rate.
- The feed walk itself (30 pages/day) is always complete, so `ops.ingest_runs.list_items` gives the
  true daily volume for scaling.
