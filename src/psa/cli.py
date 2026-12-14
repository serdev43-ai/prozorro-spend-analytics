"""`psa` command line interface."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Annotated, Any

import typer

from psa.config import get_settings
from psa.logging import configure_logging

app = typer.Typer(help="Prozorro Spend Analytics pipeline CLI.", no_args_is_help=True)
ingest_app = typer.Typer(help="Ingest a source into bronze.", no_args_is_help=True)
load_app = typer.Typer(help="Load bronze partitions into a warehouse.", no_args_is_help=True)
dq_app = typer.Typer(help="Data quality checks outside dbt.", no_args_is_help=True)
ops_app = typer.Typer(help="Operational metadata.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
app.add_typer(load_app, name="load")
app.add_typer(dq_app, name="dq")
app.add_typer(ops_app, name="ops")

StartOpt = Annotated[date, typer.Option("--start", formats=["%Y-%m-%d"], help="Inclusive UTC date")]
EndOpt = Annotated[date, typer.Option("--end", formats=["%Y-%m-%d"], help="Exclusive UTC date")]
RunIdOpt = Annotated[str | None, typer.Option("--run-id", help="Defaults to a generated id")]


def _summary(result: object) -> None:
    from psa.pipeline import IngestResult

    assert isinstance(result, IngestResult)
    out = {
        "run_id": result.run.run_id,
        "status": result.run.status,
        "details_fetched": result.run.details_fetched,
        "rows_written": result.run.rows_written,
        "partitions": [
            {
                "partition": p.partition.isoformat(),
                "rows": p.rows_after,
                "changed": p.changed,
                "sha256": p.sha256[:16],
            }
            for p in result.partitions
        ],
    }
    typer.echo(json.dumps(out, indent=2))


@app.callback()
def _main(
    log_level: Annotated[str, typer.Option(help="Log level")] = "INFO",
    pretty: Annotated[bool, typer.Option(help="Human-readable logs instead of JSON")] = False,
) -> None:
    configure_logging(log_level, json=not pretty)


@ingest_app.command("prozorro")
def ingest_prozorro(
    start: StartOpt,
    end: EndOpt,
    max_tenders: Annotated[int | None, typer.Option(help="Cap detail fetches")] = None,
    sample_pct: Annotated[float | None, typer.Option(help="Sample percent by id hash")] = None,
    run_id: RunIdOpt = None,
) -> None:
    """Walk the Prozorro change feed for [start, end) and write bronze."""
    from psa.pipeline import day_bounds
    from psa.pipeline import ingest_prozorro as run

    ws, we = day_bounds(start, end)
    _summary(
        run(get_settings(), ws, we, run_id=run_id, max_tenders=max_tenders, sample_pct=sample_pct)
    )


@ingest_app.command("nbu")
def ingest_nbu(
    start: StartOpt,
    end: EndOpt,
    refetch: Annotated[bool, typer.Option(help="Ignore cached bronze days")] = False,
    run_id: RunIdOpt = None,
) -> None:
    """Fetch NBU FX rates for [start, end) and write bronze."""
    from psa.pipeline import ingest_nbu as run

    _summary(run(get_settings(), start, end, run_id=run_id, refetch=refetch))


OptStart = Annotated[
    date | None, typer.Option("--start", formats=["%Y-%m-%d"], help="Inclusive; default all")
]
OptEnd = Annotated[
    date | None, typer.Option("--end", formats=["%Y-%m-%d"], help="Exclusive; default all")
]


@load_app.command("duckdb")
def load_duckdb(
    start: OptStart = None,
    end: OptEnd = None,
    changed_only: Annotated[bool, typer.Option(help="Skip partitions already loaded")] = False,
) -> None:
    """Replace raw partitions in the local DuckDB warehouse (DELETE + INSERT per partition)."""
    from psa.load.duckdb_loader import load_range

    res = load_range(get_settings(), start, end, changed_only=changed_only)
    loaded = [r for r in res if not r.skipped]
    typer.echo(
        json.dumps(
            {
                "partitions_loaded": len(loaded),
                "partitions_skipped": len(res) - len(loaded),
                "rows": sum(r.rows for r in loaded),
            }
        )
    )


def _bq_summary(res: list[Any]) -> None:
    loaded = [r for r in res if not r.skipped]
    typer.echo(
        json.dumps(
            {
                "jobs": len(loaded),
                "partitions_skipped": len(res) - len(loaded),
                "rows": sum(r.rows for r in loaded),
                "output_bytes": sum(r.output_bytes or 0 for r in loaded),
            }
        )
    )


@load_app.command("bigquery")
def load_bigquery(
    start: OptStart = None,
    end: OptEnd = None,
    changed_only: Annotated[bool, typer.Option(help="Skip partitions already loaded")] = False,
    mode: Annotated[
        str | None, typer.Option(help="partition (default) or table (whole-table truncate)")
    ] = None,
) -> None:
    """Load raw partitions into BigQuery with load jobs (WRITE_TRUNCATE, never DML)."""
    from psa.load.bigquery_loader import load_range

    _bq_summary(load_range(get_settings(), start, end, changed_only=changed_only, mode=mode))


@app.command()
def backfill(
    start: StartOpt,
    end: EndOpt,
    source: Annotated[str, typer.Option(help="prozorro | nbu | all")] = "all",
    max_tenders: Annotated[int | None, typer.Option(help="Cap detail fetches per day")] = None,
) -> None:
    """Re-ingest a date range day by day (no Airflow needed). Idempotent."""
    from psa.pipeline import day_bounds, iter_days
    from psa.pipeline import ingest_nbu as run_nbu
    from psa.pipeline import ingest_prozorro as run_prozorro

    s = get_settings()
    if source in {"nbu", "all"}:
        _summary(run_nbu(s, start, end))
    if source in {"prozorro", "all"}:
        for d0, d1 in iter_days(start, end):
            ws, we = day_bounds(d0, d1)
            _summary(run_prozorro(s, ws, we, max_tenders=max_tenders))


@dq_app.command("reconcile")
def dq_reconcile(
    start: OptStart = None,
    end: OptEnd = None,
    run_id: RunIdOpt = None,
) -> None:
    """Compare bronze manifests with warehouse partitions; append results to ops.dq_results."""
    from psa.dq.reconcile import reconcile
    from psa.pipeline import new_run_id

    results = reconcile(get_settings(), run_id or new_run_id(), start, end)
    failed = [r for r in results if r.status == "fail"]
    typer.echo(
        json.dumps(
            {
                "checks": len(results),
                "failed": len(failed),
                "failures": [
                    {
                        "check": r.check_name,
                        "table": r.table_name,
                        "partition": r.partition_date.isoformat(),
                        "expected": r.expected,
                        "actual": r.actual,
                        "detail": r.detail,
                    }
                    for r in failed[:20]
                ],
            },
            indent=2,
        )
    )
    if failed:
        raise typer.Exit(code=1)


@ops_app.command("ingest-dbt-artifacts")
def ops_ingest_dbt_artifacts(
    path: Annotated[Path, typer.Option(help="dbt run_results.json")] = Path(
        "dbt/target/run_results.json"
    ),
) -> None:
    """Append the last dbt invocation's node results to ops.dbt_runs."""
    from psa.load.duckdb_loader import connect
    from psa.ops.dbt_artifacts import ingest_run_results

    with connect(get_settings().duckdb_path) as con:
        n = ingest_run_results(con, path)
    typer.echo(json.dumps({"rows": n, "path": str(path)}))


@app.command("bq-rehydrate")
def bq_rehydrate(start: OptStart = None, end: OptEnd = None) -> None:
    """Reload BigQuery raw from local bronze (e.g. after Sandbox table expiration)."""
    from psa.load.bigquery_loader import load_range

    _bq_summary(load_range(get_settings(), start, end, changed_only=False, run_id="rehydrate"))


@app.command("export-marts")
def export_marts(
    out_dir: Annotated[Path, typer.Option(help="Output directory")] = Path("dashboard/data"),
) -> None:
    """Export aggregate and ops marts to Parquet for the dashboard (privacy and size guards)."""
    from psa.export import ExportGuardFailed
    from psa.export import export_marts as run

    try:
        res = run(get_settings().duckdb_path, out_dir)
    except ExportGuardFailed as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    typer.echo(json.dumps({"tables": len(res.tables), "bytes": res.total_bytes}))


if __name__ == "__main__":  # pragma: no cover
    app()
