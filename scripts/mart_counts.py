"""Print row counts of every mart in the local DuckDB warehouse (used by `make demo`)."""

from __future__ import annotations

import json
import os

import duckdb


def main() -> None:
    path = os.environ.get("DUCKDB_PATH", "data/warehouse/psa.duckdb")
    con = duckdb.connect(path, read_only=True)
    tables = con.execute(
        "select table_name from information_schema.tables "
        "where table_schema = 'marts' order by table_name"
    ).fetchall()
    counts = {t: con.execute(f"select count(*) from marts.{t}").fetchall()[0][0] for (t,) in tables}
    print(json.dumps({"duckdb": path, "marts": counts}, indent=2))


if __name__ == "__main__":
    main()
