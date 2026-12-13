"""Ingestion use cases shared by the CLI and the Airflow DAGs."""

from __future__ import annotations

import json
import time
import uuid
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from psa.bronze.layout import list_partitions, table_dir
from psa.bronze.writer import PartitionResult, read_keys, write_partitioned
from psa.config import Settings
from psa.contracts import drift
from psa.contracts.validate import enforce_threshold, validate_records
from psa.logging import bind_run, get_logger
from psa.ops.metrics import IngestRun, write_drift_log, write_ingest_run
from psa.sources.faults import FaultConfig
from psa.sources.nbu.client import CONTRACT_VERSION as FX_CONTRACT
from psa.sources.nbu.client import FX_KEY, FX_SCHEMA, NbuClient, project_rates
from psa.sources.prozorro.client import ProzorroClient
from psa.sources.prozorro.details import DetailStats, FetchedTender, fetch_details, select
from psa.sources.prozorro.feed import FeedStats, iter_changes, to_utc
from psa.sources.prozorro.models import CONTRACT_VERSION as TENDER_CONTRACT
from psa.sources.prozorro.project import TENDER_KEY, TENDER_SCHEMA, project

log = get_logger(__name__)

QUARANTINE_SCHEMA = pa.schema(
    [
        ("tender_id", pa.string()),
        ("date_modified", pa.string()),
        ("reason", pa.string()),
        ("run_id", pa.string()),
        ("payload", pa.string()),
    ]
)


@dataclass
class IngestResult:
    run: IngestRun
    partitions: list[PartitionResult] = field(default_factory=list)


def new_run_id() -> str:
    return f"cli__{datetime.now(UTC):%Y%m%dT%H%M%S}__{uuid.uuid4().hex[:8]}"


def day_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    return (
        datetime.combine(start, datetime.min.time(), tzinfo=UTC),
        datetime.combine(end, datetime.min.time(), tzinfo=UTC),
    )


def _dates(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days)]


def _inject_drift(docs: list[dict[str, Any]], rate: float, faults: FaultConfig) -> None:
    """FAULT_DRIFT_RATE: rename a required field in a share of records (failure drill)."""
    if rate <= 0:
        return
    for d in docs:
        if faults.rng.random() < rate and "procurementMethodType" in d:
            d["procurementMethodTypeRenamed"] = d.pop("procurementMethodType")


def _write_quarantine(settings: Settings, run_id: str, items: list[Any]) -> int:
    if not items:
        return 0
    by_day: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for q in items:
        dm = q.doc.get("dateModified") or ""
        try:
            day = to_utc(dm).date().isoformat()
        except ValueError:
            day = "unknown"
        by_day[day].append(
            {
                "tender_id": q.doc.get("id"),
                "date_modified": dm,
                "reason": q.reason,
                "run_id": run_id,
                "payload": json.dumps(q.doc, ensure_ascii=False),
            }
        )
    for day, rows in by_day.items():
        path = settings.quarantine_dir / "prozorro" / "tenders" / f"modified_date={day}"
        path.mkdir(parents=True, exist_ok=True)
        pq.write_table(
            pa.Table.from_pylist(rows, schema=QUARANTINE_SCHEMA),
            path / f"{run_id.replace(':', '_')}.parquet",
        )
    return len(items)


def ingest_prozorro(
    settings: Settings,
    start: datetime,
    end: datetime,
    *,
    run_id: str | None = None,
    max_tenders: int | None = None,
    sample_pct: float | None = None,
    client: ProzorroClient | None = None,
) -> IngestResult:
    """Ingest tender versions with start <= dateModified < end (UTC) into bronze."""
    run_id = run_id or new_run_id()
    bind_run(run_id=run_id, source="prozorro", window=f"{start.isoformat()}/{end.isoformat()}")
    faults = FaultConfig.from_env()
    run = IngestRun(run_id=run_id, source="prozorro", window_start=start, window_end=end)
    root = table_dir(settings.bronze_dir, "prozorro", "tenders")
    t0 = time.monotonic()
    own_client = client is None
    client = client or ProzorroClient.from_settings(settings)
    feed_stats, det_stats = FeedStats(), DetailStats()
    result = IngestResult(run)
    try:
        known_raw = read_keys(
            root, "modified_date", _dates(start.date(), end.date() + timedelta(days=1)), TENDER_KEY
        )
        known = {(tid, dm.isoformat()) for tid, dm in known_raw}
        items = iter_changes(
            client,
            start,
            end,
            page_limit=settings.prozorro_page_limit,
            opt_fields=settings.prozorro_opt_fields,
            stats=feed_stats,
            duplicate_pages=faults.duplicate_pages,
        )
        chosen = select(
            items,
            known=known,
            method_types=settings.method_type_filter,
            sample_pct=sample_pct if sample_pct is not None else settings.prozorro_sample_pct,
            max_tenders=max_tenders
            if max_tenders is not None
            else settings.prozorro_max_tenders_per_window,
            stats=det_stats,
        )
        fetched: list[FetchedTender] = list(
            fetch_details(
                client,
                chosen,
                stats=det_stats,
                workers=settings.prozorro_detail_workers,
                kill_after_n=faults.kill_after_n,
            )
        )
        docs = [f.doc for f in fetched]
        _inject_drift(docs, faults.drift_rate, faults)

        report = drift.detect(docs)
        run.drift_new_fields = len(report.new_fields)
        write_drift_log(settings.ops_dir, "prozorro", run_id, report.rows(run_id))
        if report.new_fields:
            log.warning("schema_drift_new_fields", paths=sorted(report.new_fields)[:20])
        if report.unknown_enum_values:
            log.warning("schema_drift_unknown_enum", paths=dict(report.unknown_enum_values))

        validation = validate_records(docs)
        run.quarantined = _write_quarantine(settings, run_id, validation.quarantined)
        enforce_threshold(validation, settings.quarantine_max_share)

        valid_ids = {id(d) for d in validation.valid}
        ingested_at = datetime.now(UTC)
        rows = [
            project(
                f.doc,
                run_id=run_id,
                ingested_at=ingested_at,
                source_url=f.source_url,
                http_status=f.http_status,
            )
            for f in fetched
            if id(f.doc) in valid_ids
        ]
        result.partitions = write_partitioned(
            rows,
            table_root=root,
            schema=TENDER_SCHEMA,
            partition_col="modified_date",
            key=TENDER_KEY,
            event_ts_col="date_modified",
            contract_version=TENDER_CONTRACT,
            run_id=run_id,
        )
        run.rows_written = sum(p.new_rows for p in result.partitions if p.changed)
        run.partitions_changed = sum(p.changed for p in result.partitions)
        run.bytes_written = sum(p.bytes for p in result.partitions if p.changed)
        run.status = "success"
    except Exception as exc:
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"[:500]
        raise
    finally:
        run.pages = feed_stats.pages
        run.list_items = feed_stats.list_items
        run.details_fetched = det_stats.fetched
        run.details_404 = det_stats.not_found
        run.skipped_known = det_stats.skipped_known
        run.http_requests = client.stats["requests"]
        run.http_retries = client.stats["retries"]
        run.duration_s = round(time.monotonic() - t0, 2)
        write_ingest_run(settings.ops_dir, run)
        log.info(
            "ingest_finished",
            status=run.status,
            pages=run.pages,
            list_items=run.list_items,
            in_window=feed_stats.in_window,
            selected=det_stats.selected,
            skipped_sample=det_stats.skipped_sample,
            skipped_known=det_stats.skipped_known,
            skipped_cap=det_stats.skipped_cap,
            fetched=det_stats.fetched,
            not_found=det_stats.not_found,
            retries=run.http_retries,
            rows_written=run.rows_written,
            partitions_changed=run.partitions_changed,
            duration_s=run.duration_s,
        )
        if own_client:
            client.close()
    return result


def ingest_nbu(
    settings: Settings,
    start: date,
    end: date,
    *,
    run_id: str | None = None,
    refetch: bool = False,
    client: NbuClient | None = None,
) -> IngestResult:
    """Fetch FX rates for [start, end); bronze is the cache, complete days are not refetched."""
    run_id = run_id or new_run_id()
    bind_run(run_id=run_id, source="nbu", window=f"{start}/{end}")
    ws, we = day_bounds(start, end)
    run = IngestRun(run_id=run_id, source="nbu", window_start=ws, window_end=we)
    root = table_dir(settings.bronze_dir, "nbu", "fx_rates")
    result = IngestResult(run)
    t0 = time.monotonic()
    own_client = client is None
    client = client or NbuClient.from_settings(settings)
    try:
        wanted = set(settings.nbu_currency_list)
        have = read_keys(root, "rate_date", _dates(start, end), ("rate_date", "currency_code"))
        missing = [
            d
            for d in _dates(start, end)
            if refetch or not wanted <= {c for dd, c in have if dd == d}
        ]
        if missing:
            raw, url = client.fetch_range(min(missing), max(missing) + timedelta(days=1))
            rows = [
                r
                for r in project_rates(
                    raw,
                    settings.nbu_currency_list,
                    run_id=run_id,
                    ingested_at=datetime.now(UTC),
                    source_url=url,
                )
                if r["rate_date"] in set(missing)
            ]
            result.partitions = write_partitioned(
                rows,
                table_root=root,
                schema=FX_SCHEMA,
                partition_col="rate_date",
                key=FX_KEY,
                event_ts_col="_ingested_at",
                contract_version=FX_CONTRACT,
                run_id=run_id,
            )
        run.rows_written = sum(p.new_rows for p in result.partitions if p.changed)
        run.partitions_changed = sum(p.changed for p in result.partitions)
        run.bytes_written = sum(p.bytes for p in result.partitions if p.changed)
        run.status = "success"
    except Exception as exc:
        run.status = "failed"
        run.error = f"{type(exc).__name__}: {exc}"[:500]
        raise
    finally:
        run.http_requests = client.stats["requests"]
        run.http_retries = client.stats["retries"]
        run.duration_s = round(time.monotonic() - t0, 2)
        write_ingest_run(settings.ops_dir, run)
        log.info(
            "ingest_finished",
            status=run.status,
            rows_written=run.rows_written,
            partitions_changed=run.partitions_changed,
            duration_s=run.duration_s,
        )
        if own_client:
            client.close()
    return result


def iter_days(start: date, end: date) -> Iterator[tuple[date, date]]:
    for d in _dates(start, end):
        yield d, d + timedelta(days=1)


def bronze_partitions(settings: Settings, source: str, table: str, col: str) -> list[date]:
    return list_partitions(table_dir(settings.bronze_dir, source, table), col)
