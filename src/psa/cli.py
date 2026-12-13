"""`psa` command line interface."""

from __future__ import annotations

import json
from datetime import date
from typing import Annotated

import typer

from psa.config import get_settings
from psa.logging import configure_logging

app = typer.Typer(help="Prozorro Spend Analytics pipeline CLI.", no_args_is_help=True)
ingest_app = typer.Typer(help="Ingest a source into bronze.", no_args_is_help=True)
load_app = typer.Typer(help="Load bronze partitions into a warehouse.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
app.add_typer(load_app, name="load")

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


@load_app.command("bigquery")
def load_bigquery(start: StartOpt, end: EndOpt) -> None:
    """Load raw partitions into BigQuery via load jobs (WRITE_TRUNCATE)."""
    raise NotImplementedError("phase 6")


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


@app.command("bq-rehydrate")
def bq_rehydrate(start: StartOpt, end: EndOpt) -> None:
    """Reload BigQuery raw from local bronze after Sandbox expiration."""
    raise NotImplementedError("phase 6")


@app.command("export-marts")
def export_marts() -> None:
    """Export aggregate marts to Parquet for the dashboard."""
    raise NotImplementedError("phase 8")


if __name__ == "__main__":  # pragma: no cover
    app()
