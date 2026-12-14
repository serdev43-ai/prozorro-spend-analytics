# Airflow 3.4.1 + the `psa` package (installed under Airflow's constraints) + dbt in its own venv.
# dbt pins its own protobuf/google-* versions; a separate virtualenv keeps them away from Airflow's
# constraint set (ADR-0008). DAGs call dbt through its absolute path.
ARG AIRFLOW_VERSION=3.4.1
ARG PYTHON_VERSION=3.12
FROM apache/airflow:${AIRFLOW_VERSION}-python${PYTHON_VERSION}
ARG AIRFLOW_VERSION
ARG PYTHON_VERSION

USER airflow
ENV DBT_VENV=/opt/airflow/dbt-venv
RUN python -m venv "${DBT_VENV}" \
 && "${DBT_VENV}/bin/pip" install --no-cache-dir \
      dbt-core==1.12.8 dbt-duckdb==1.11.1 dbt-bigquery==1.12.5 duckdb==2.0.1

COPY --chown=airflow:0 pyproject.toml README.md /opt/psa/
COPY --chown=airflow:0 src /opt/psa/src
COPY --chown=airflow:0 contracts /opt/psa/contracts
RUN pip install --no-cache-dir \
      --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-${PYTHON_VERSION}.txt" \
      "/opt/psa[bigquery]"

ENV DBT_BIN=${DBT_VENV}/bin/dbt \
    PSA_PROJECT_DIR=/opt/airflow/project
