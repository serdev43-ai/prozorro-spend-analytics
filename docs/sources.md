# Source findings

All facts below were observed against the live APIs on **2026-12-13** with
`scripts/explore_prozorro.py` (politely, ≤ 2 req/s) and ad-hoc `curl`. Raw answers that the tests
depend on are recorded in `tests/fixtures/` (pseudonymised, see [privacy.md](privacy.md)).

## Prozorro (OpenProcurement API 2.5)

Base URL `https://public.api.openprocurement.org/api/2.5`, no key, `server: Prozorro`.

| Question | Finding (evidence) |
|---|---|
| Feed endpoint | `GET /tenders?offset=&limit=&opt_fields=&descending=` → `{"data": [...], "next_page": {offset, path, uri}, "prev_page": {...}}` |
| Item fields without `opt_fields` | `id`, `dateModified` only |
| `opt_fields` honoured? | Yes. `opt_fields=procurementMethodType,status,tenderID` adds exactly those keys; `opt_fields=lots` also works (used once to find a multi-lot fixture) |
| `offset` format | Accepts an epoch float (`1796860800.0`) **or** an ISO timestamp (`2026-12-10T00:00:00+00:00`) — both returned the same first item. `next_page.offset` looks like `1796860994.452.1.290e34b2…`: `<epoch seconds>.<ms>.<n>.<hash>` |
| Ordering | Ascending by server-side "public modified" time, **not strictly by `dateModified`**: in one 1 000-item page from 2026-12-10 we counted 11 inversions, max 1.37 s behind the running maximum. The walker therefore starts 2 min before the window, keeps going 2 min past its end and filters each item by its own `dateModified` |
| Max `limit` | 1 000. `limit=5000` → HTTP 200 with 1 000 items (silently capped) |
| `descending=1` | Works: newest first (`2026-12-13T15:40:44+02:00`, …) |
| Head of feed | `offset` in the future → `data: []` with `next_page` still present. We stop and poll again in ≥ 5 min |
| Timestamps | Kyiv local offset (`+02:00` in December, `+03:00` in summer). Normalised to UTC everywhere; partitions use the UTC date |
| Cookies | `SESSION` cookie (signed cluster time), not `SERVER_ID`. httpx keeps it per client session |
| Rate-limit headers | None returned (`content-type`, `set-cookie`, `vary`, `content-encoding`, `server` only). No `Retry-After` seen; the client still honours it |
| Detail 404 | `GET /tenders/000…0` → 404. Counted and skipped |
| `mode=test` tenders | None in 18 sampled details; `is_test` flag kept in raw and filtered in staging |
| Classification scheme | `items[].classification.scheme` = `ДК021` (the Ukrainian CPV, ДК 021:2015), not `CPV` |
| Contracts in the tender document | `contracts[]` has `id, awardID, contractID, status, date, title, value{amount, amountNet, currency, valueAddedTaxIncluded}` — **no `dateSigned` and no `suppliers`**. Suppliers come from the award (`awardID`), the date from `contracts[].date` (see ADR-0011 in phase 3) |
| `numberOfBids` | Absent in all 18 sampled details → competition is computed from `bids[]` |
| Bid statuses seen | `active` only (bids are published after the auction) |
| Suppliers | 1 supplier per award in all samples; identifiers: `UA-EDR` with 8 digits (legal entities, EDRPOU) or 10 digits (individual entrepreneurs, RNOKPP) — 7 of 20 awards were individuals |

### Volume

| Measure | Value | How |
|---|---|---|
| Tenders modified on 2026-12-10 (UTC) | **29 757** | feed walk with `opt_fields`, 30 pages in 15.3 s |
| … by method | reporting 19 248 · priceQuotation 5 282 · aboveThreshold 3 236 · belowThreshold 803 · negotiation 698 · negotiation.quick 410 · requestForProposal 65 · other 15 | same walk |
| Tenders modified on 2026-12-11 (UTC) | **31 040** in window (32 000 listed incl. grace) | `psa ingest prozorro --start 2026-12-11 --end 2026-12-12 --sample-pct 0.5` |
| Detail size | median 124.6 KB, max 411.6 KB on a mixed sample of 17; median 25.5 KB on the 166-tender 0.5 % sample (mostly `reporting`) | explore script / bronze payloads |
| `documents` share of a detail | ~50 % (63 309 → 31 922 bytes on one tender) | strip test |
| Bronze size | 166 versions → 1 352 489 bytes (**≈ 8.1 KB/version**, zstd Parquet incl. full payload) | `ls -l` of the partition |
| Raw projection size | ≈ 1.0 KB/version (zstd Parquet without payload) | projection of the same rows |

Estimates for the full feed: ~30 000 details/day ÷ 5 req/s ≈ **100 min/day** of fetching,
≈ 245 MB/day of bronze (≈ 7.3 GB/month). At 2 % sample (ADR-0009): ≈ 600 details ≈ 2 min/day,
≈ 5 MB/day of bronze.

## NBU (National Bank of Ukraine)

| Question | Finding |
|---|---|
| Single date | `GET https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?valcode=USD&date=YYYYMMDD&json` → `[{r030, txt, rate, cc, exchangedate, special}]` |
| Range | `GET https://bank.gov.ua/NBU_Exchange/exchange_site?start=YYYYMMDD&end=YYYYMMDD&sort=exchangedate&order=asc&json` → adds `enname, units, rate_per_unit, group, calcdate`. `end` is inclusive. Without `valcode` it returns all currencies |
| Currencies | 45 on 2026-12-11 (incl. USD, EUR, PLN, GBP, metals XAU/XAG/XPT/XPD and XDR) |
| Weekends/holidays | Present: 2026-12-05/06 (Sat/Sun) carry the rate computed on 2026-12-03 (`calcdate`). The as-of join in dbt still forward-fills over a calendar spine in case of gaps |
| Cost | One request for a whole year: `psa ingest nbu --start 2026-01-01 --end 2026-12-14` wrote 347 daily partitions (4.1 MB); a second run made **0** requests (bronze is the cache) |
