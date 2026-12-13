"""`psa` command line interface."""

from __future__ import annotations

from datetime import date
from typing import Annotated

import typer

from psa.logging import configure_logging

app = typer.Typer(help="Prozorro Spend Analytics pipeline CLI.", no_args_is_help=True)
ingest_app = typer.Typer(help="Ingest a source into bronze.", no_args_is_help=True)
load_app = typer.Typer(help="Load bronze partitions into a warehouse.", no_args_is_help=True)
app.add_typer(ingest_app, name="ingest")
app.add_typer(load_app, name="load")

StartOpt = Annotated[date, typer.Option("--start", formats=["%Y-%m-%d"], help="Inclusive UTC date")]
EndOpt = Annotated[date, typer.Option("--end", formats=["%Y-%m-%d"], help="Exclusive UTC date")]


@app.callback()
def _main(
    log_level: Annotated[str, typer.Option(help="Log level")] = "INFO",
    pretty: Annotated[bool, typer.Option(help="Human-readable logs instead of JSON")] = False,
) -> None:
    configure_logging(log_level, json=not pretty)


@ingest_app.command("prozorro")
def ingest_prozorro(start: StartOpt, end: EndOpt) -> None:
    """Walk the Prozorro change feed for [start, end) and write bronze."""
    raise NotImplementedError("phase 2")


@ingest_app.command("nbu")
def ingest_nbu(start: StartOpt, end: EndOpt) -> None:
    """Fetch NBU FX rates for [start, end) and write bronze."""
    raise NotImplementedError("phase 2")


@load_app.command("duckdb")
def load_duckdb(start: StartOpt, end: EndOpt) -> None:
    """Replace raw partitions in the local DuckDB warehouse."""
    raise NotImplementedError("phase 3")


@load_app.command("bigquery")
def load_bigquery(start: StartOpt, end: EndOpt) -> None:
    """Load raw partitions into BigQuery via load jobs (WRITE_TRUNCATE)."""
    raise NotImplementedError("phase 6")


@app.command()
def backfill(start: StartOpt, end: EndOpt) -> None:
    """Re-ingest a date range day by day (no Airflow needed)."""
    raise NotImplementedError("phase 2")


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
