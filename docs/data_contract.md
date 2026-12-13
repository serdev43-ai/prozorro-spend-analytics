# Data contract

- Tender: [`contracts/prozorro_tender.v2.yaml`](../contracts/prozorro_tender.v2.yaml) (ODCS v3.2.0; v1 kept for history, see [ADR-0011](adr/0011-contract-v2-optional-value.md))
- FX rate: [`contracts/nbu_fx_rate.v1.yaml`](../contracts/nbu_fx_rate.v1.yaml) (ODCS v3.2.0)
- Decision and drift policy: [ADR-0004](adr/0004-raw-data-contract-and-schema-drift.md)

| Situation | What happens | Where to look |
|---|---|---|
| New optional field | WARN log, row in `schema_drift_log`, record kept | `data/ops/schema_drift_log/` → `raw.schema_drift_log` |
| Unknown enum value | WARN log, drift row `unknown_enum_value`, record kept | same |
| Required field missing / wrong type | Record quarantined with reason | `data/quarantine/prozorro/tenders/` |
| Quarantine share > `QUARANTINE_MAX_SHARE` | Batch fails before bronze write, run marked failed, alert | `ops.ingest_runs`, Airflow task log, Telegram |

How to evolve the contract: copy to `prozorro_tender.v2.yaml`, regenerate paths with
`uv run python scripts/gen_contract.py data/bronze/prozorro/tenders`, update `TenderV1` → `TenderV2`
and `CONTRACT_VERSION`, write an ADR and a CHANGELOG entry, re-run affected windows.
