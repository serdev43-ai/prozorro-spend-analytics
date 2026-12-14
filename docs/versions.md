# Pinned versions

Checked on **2026-12-13** against PyPI, Docker Hub, the Terraform Registry, npm and dbt Hub.

| Component | Version | Source | Notes |
|---|---|---|---|
| Python | 3.12.13 | `uv python install 3.12` | Airflow image base is `python3.12` too |
| uv | 0.11.6 | local install | lockfile `uv.lock` |
| ruff | 0.17.7 | PyPI | |
| mypy | 2.4.1 | PyPI | strict on `src/` |
| pytest | 9.2.0 | PyPI | + pytest-cov 7.1.0, respx 0.23.1 |
| httpx | 0.28.x–0.29.x | PyPI | Airflow 3.4.1 constraints pin 0.28.1, so the range allows both |
| tenacity | 9.1.x | PyPI | dbt-bigquery 1.12.5 (via google-genai) requires `<9.2` |
| pydantic | 2.14.4 | PyPI | |
| pyarrow | 25.x–26.x | PyPI | Airflow constraints pin 25.0.1 |
| DuckDB | 2.0.1 | PyPI | |
| Apache Airflow | 3.4.1 | PyPI, Docker Hub `apache/airflow:3.4.1-python3.12` | see ADR-008 |
| dbt-core | 1.12.8 | PyPI | dbt v2 (Fusion) exists; adapters used here are dbt Core v1 adapters |
| dbt-duckdb | 1.11.1 | PyPI | latest release; works with dbt-core 1.12 through dbt-adapters |
| dbt-bigquery | 1.12.5 | PyPI | |
| dbt_utils | 1.4.2 | dbt Hub | |
| sqlfluff (+ templater-dbt) | 4.6.0 | PyPI | |
| google-cloud-bigquery | 3.47.x | PyPI | |
| Terraform | 1.17.3 | GitHub releases | |
| hashicorp/google provider | 8.12.0 | Terraform Registry | |
| Evidence | 40.1.8 | npm `@evidence-dev/evidence` | pinned through the template lockfile at commit 4b13d42, `npm ci` only (ADR-0012) |
| Node.js | 22 (CI), 23.2.0 (local) | nodejs.org | Evidence engines: `>= 18` |
| tflint / google ruleset | 0.66.0 / 0.41.0 | GitHub releases | run via Docker |
| trivy | 0.77.0 | Docker Hub | IaC scan, run via Docker |
| gitleaks | 8.30.0 | Docker Hub | history scan (`make secrets-scan`) |
| Playwright | latest via `uv run --with playwright` | PyPI | screenshots only, not a project dependency |

The "same minor" rule for dbt adapters from the original plan does not hold: dbt-duckdb has no 1.12 release yet. Since dbt 1.8 adapters are versioned separately from dbt-core (through `dbt-adapters`), so 1.11 dbt-duckdb + 1.12 dbt-core is a supported combination; CI proves it builds.
