# ADR-0008: Orchestration with Apache Airflow 3.4

- Status: accepted (draft in phase 1, finalised in phase 5)
- Date: 2026-12-13

## Context and problem statement

Ingestion is a daily, data-interval-driven batch with backfills, a politeness limit on the Prozorro API and a dbt step that must run after both sources land. Airflow is the most demanded orchestrator in the vacancy research (16/32 UA, 14/24 international).

## Considered options

1. Airflow 3.4.1 (latest stable, released 2026-12)
2. Airflow 2.x (older tutorials, Datasets instead of Assets)
3. Dagster / Prefect (used in project 4 instead)

## Decision outcome

Chosen: **Airflow 3.4.1** with `LocalExecutor` and a Postgres metadata DB.

- The official `docker-compose.yaml` for 3.4.1 is published (checked 2026-12-13, 337 lines, CeleryExecutor + Redis by default). We trim it to LocalExecutor without Redis/worker/flower, which brings the stack to api-server, scheduler, dag-processor, triggerer and Postgres — fits in ~4 GB.
- Image `apache/airflow:3.4.1-python3.12` exists on Docker Hub; constraints file `constraints-3.4.1/constraints-3.12.txt` exists and already pins compatible `duckdb==2.0.1`, `pydantic==2.14.4`, `structlog`, `typer`, `tenacity==9.1.4`, `httpx==0.28.1`, `pyarrow==25.0.1`, `google-cloud-bigquery==3.47.1`. The project's dependency ranges are set to accept these pins, so `psa` installs into the Airflow environment under the constraints file.
- dbt goes into a separate virtualenv inside the image (it pins its own protobuf/google libs); DAGs call it through `BashOperator`.
- Assets (Airflow 3 name for Datasets) trigger `warehouse_load` after both ingestion DAGs.

### Consequences

- Good: current API (Assets, `airflow backfill create`), long support window.
- Bad: fewer tutorials than 2.x; SLA misses were removed in 3.x, freshness is handled by dbt source freshness + alerts instead.
