"""Export dashboard tables from the DuckDB warehouse to Parquet (`psa export-marts`).

Only aggregates, ops marts and small lookup dimensions leave the warehouse: no facts, no
per-tender rows. Two guards run before anything is written:

* privacy: no text value may contain a 10-digit number (the shape of an individual entrepreneur's
  RNOKPP); individuals must already be pseudonymised in marts (docs/privacy.md);
* completeness: no exported table may be empty (Evidence cannot load a 0-row source);
* size: the export must stay under `max_total_mb` (the dashboard is built in CI and served
  statically).
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import duckdb

from psa.logging import get_logger

log = get_logger(__name__)

LOOKUPS = ("dim_region", "dim_procurement_method", "cpv_divisions")
RNOKPP = r"(^|[^0-9])[0-9]{10}([^0-9]|$)"
# Pseudonyms are hex digests ("IND:<16 hex>", "Individual entrepreneur #<8 hex>") and dbt invocation
# ids are UUIDs; a hex string can contain ten decimal digits in a row by chance (a UUID ending in
# "...-2f2525457228" stopped the export on 2026-12-20). Exactly these tokens are blanked before the
# check, so a real id next to them is still caught.
PSEUDONYM = (
    r"(IND:[0-9a-f]{16}|Individual entrepreneur #[0-9a-f]{8}"
    r"|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)


class ExportGuardFailed(RuntimeError):
    pass


@dataclass
class ExportResult:
    out_dir: Path
    tables: dict[str, int] = field(default_factory=dict)
    total_bytes: int = 0


def export_tables(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        "select table_name from information_schema.tables where table_schema = 'marts' "
        "and (table_name like 'agg\\_%' escape '\\' or table_name like 'ops\\_%' escape '\\' "
        "or table_name in (select unnest(?))) order by table_name",
        [list(LOOKUPS)],
    ).fetchall()
    return [r[0] for r in rows]


def _privacy_violations(con: duckdb.DuckDBPyConnection, table: str) -> list[str]:
    cols = con.execute(
        "select column_name from information_schema.columns where table_schema = 'marts' "
        "and table_name = ? and data_type = 'VARCHAR'",
        [table],
    ).fetchall()
    out = []
    for (col,) in cols:
        n = con.execute(
            f'select count(*) from marts."{table}" '
            f"where regexp_matches(regexp_replace(\"{col}\", ?, '', 'g'), ?)",
            [PSEUDONYM, RNOKPP],
        ).fetchall()[0][0]
        if n:
            out.append(f"marts.{table}.{col}: {n} values contain a 10-digit number")
        if col.endswith("_key"):
            # Only an EDRPOU (8 digits) is a public UA-EDR id; anything else there is a person.
            n = con.execute(
                f'select count(*) from marts."{table}" where starts_with("{col}", \'UA-EDR:\') '
                f"and not regexp_full_match(\"{col}\", 'UA-EDR:[0-9]{{8}}')"
            ).fetchall()[0][0]
            if n:
                out.append(f"marts.{table}.{col}: {n} UA-EDR keys are not an 8-digit EDRPOU")
    return out


def export_marts(db_path: Path, out_dir: Path, *, max_total_mb: float = 20.0) -> ExportResult:
    out_dir.mkdir(parents=True, exist_ok=True)
    res = ExportResult(out_dir)
    with duckdb.connect(str(db_path), read_only=True) as con:
        tables = export_tables(con)
        if not tables:
            raise ExportGuardFailed(f"no marts found in {db_path}; run dbt build first")
        problems = [v for t in tables for v in _privacy_violations(con, t)]
        # Evidence 40 writes an invalid Parquet for a 0-row source and the build crashes.
        problems += [
            f"marts.{t} is empty (the dashboard cannot load an empty source)"
            for t in tables
            if not con.execute(f'select count(*) from marts."{t}"').fetchall()[0][0]
        ]
        if problems:
            raise ExportGuardFailed("export guard: " + "; ".join(problems))

        tmp = out_dir / ".tmp"
        tmp.mkdir(exist_ok=True)
        for t in tables:
            target = tmp / f"{t}.parquet"
            con.execute(
                f"copy (select * from marts.\"{t}\") to '{target}' "
                "(format parquet, compression zstd)"
            )
            res.tables[t] = int(con.execute(f'select count(*) from marts."{t}"').fetchall()[0][0])
        span = con.execute(
            "select min(modified_date), max(modified_date), count(*) from raw.prozorro_tenders"
        ).fetchall()[0]

    res.total_bytes = sum(p.stat().st_size for p in tmp.glob("*.parquet"))
    if res.total_bytes > max_total_mb * 1024 * 1024:
        raise ExportGuardFailed(f"export is {res.total_bytes / 1e6:.1f} MB > {max_total_mb} MB")

    # Replace the previous export only once everything passed.
    for old in out_dir.glob("*.parquet"):
        old.unlink()
    for new in tmp.glob("*.parquet"):
        new.rename(out_dir / new.name)
    tmp.rmdir()
    meta = {
        "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "bronze_modified_date_min": str(span[0]),
        "bronze_modified_date_max": str(span[1]),
        "raw_tender_versions": span[2],
        "tables": res.tables,
        "total_bytes": res.total_bytes,
    }
    (out_dir / "_export.json").write_text(json.dumps(meta, indent=2) + "\n")
    log.info("marts_exported", out_dir=str(out_dir), tables=len(res.tables), bytes=res.total_bytes)
    return res


def contains_rnokpp(text: str) -> bool:
    """Python mirror of the SQL guard, for tests."""
    return re.search(RNOKPP, text) is not None
