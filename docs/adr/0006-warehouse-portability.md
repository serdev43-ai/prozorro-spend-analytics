# ADR-0006: One dbt project for DuckDB and BigQuery

- Status: accepted
- Date: 2026-12-13

## Context

Dev and CI run on DuckDB (free, local, fast); prod runs on BigQuery Sandbox (ADR-003), with
MotherDuck as fallback. Writing the models twice would double the work and drift apart.

## Decision

One dbt project with four targets (`dev`, `ci` = DuckDB file; `prod` = BigQuery; `prod_md` =
MotherDuck). Engine differences live in macros (`macros/cross_db/`):

| Need | DuckDB | BigQuery | Macro |
|---|---|---|---|
| Scalar from JSON string | `json_extract_string(x, '$.a')` | `json_value(x, '$.a')` | `json_value` |
| JSON fragment | `cast(json_extract(x, '$.a') as varchar)` | `json_query(x, '$.a')` | `json_query` |
| Unnest a JSON array | `cross join unnest(cast(json_extract(x, '$[*]') as varchar[]))` | `cross join unnest(json_query_array(x, '$'))` | `json_array_elements` |
| ISO string → UTC timestamp | `cast(x as timestamptz)` (session TimeZone pinned to UTC) | `timestamp(x)` | `to_utc_ts` |
| Money type | `decimal(20,2)` | `numeric` | `type_money` / `money` |
| 64-bit float | `double` (`dbt.type_float()` is 32-bit `float` on DuckDB) | `float64` | `type_double` |
| SHA-256 hex | `sha256(x)` | `to_hex(sha256(x))` | `sha256_hex` |
| Full regex match | `regexp_full_match` | `regexp_contains(x, r'^…$')` | `regexp_full_match` |

dbt's own cross-db macros (`dbt.date_trunc`, `dbt.type_int`, `dbt_utils.date_spine`,
`dbt_utils.safe_divide`, `dbt_utils.generate_surrogate_key`) cover the rest. `QUALIFY` works on both
(we always add `where true` because BigQuery historically required a WHERE/GROUP BY/HAVING with it).
BigQuery-only configs (`partition_by`, `cluster_by`) are set conditionally on `target.type`.

Intermediate models are **views**, not ephemeral: they are reused by several marts (ephemeral would
inline them repeatedly), they can be inspected while debugging, and views cost nothing on the
Sandbox (storage is charged for tables only).

## Consequences

- CI proves the SQL on DuckDB only; BigQuery-specific breakage shows up in `prod-dbt.yml` runs.
- `date_trunc`-style differences (e.g. `extract(dayofweek)` 0- vs 1-based) are handled inline where
  they occur (`dim_date.is_weekend`).
