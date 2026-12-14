---
title: About
---

## Sources

- **Prozorro**, Ukraine's public e-procurement system: public API 2.5
  (`public.api.openprocurement.org/api/2.5`): change feed and tender documents. Prozorro publishes procurement data as open data; this
  dashboard shows derived aggregates and is not an official Prozorro product.
- **National Bank of Ukraine** official exchange rates (`bank.gov.ua` `NBU_Exchange/exchange_site`).
  Values are converted at the rate valid on the contract or tender date.

## Scope

A deterministic 2 % sample of tender versions (by tender id hash, ADR-0009), so absolute totals
are a small fraction of national spending. Shares, averages, savings and concentration are
estimated from the sample. Period: see the freshness section on the
[Pipeline health](../pipeline-health) page.

## Privacy

Individual entrepreneurs (ФОП) are identified in Prozorro by a personal tax number. They appear
here only as "Individual entrepreneur #hash", where the hash is a salted SHA-256 whose salt is
secret. The export to this dashboard fails if any text value contains a 10-digit number. Legal
entities (8-digit EDRPOU) are shown by name, as published.

## Method

Batch ELT: Prozorro + NBU → bronze Parquet → DuckDB / BigQuery raw → dbt staging, intermediate
and Kimball marts with SCD2 dimensions → aggregates exported to this static site. Every number
on these pages comes from the marts; spot checks against direct SQL are in `docs/dashboard.md`.

## Limitations

- Sample-based; small divisions, regions and buyers rest on few contracts.
- Buyer attributes come from each tender's own `procuringEntity`, so spelling variants of the same
  buyer (e.g. Latin look-alike letters) create extra SCD2 versions.
- "Savings" compares contracts with the buyer's own expected value, not with market prices.
