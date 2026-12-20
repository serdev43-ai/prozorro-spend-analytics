# Prozorro Spend Analytics — developer entry points. `make help` lists targets.
SHELL := /bin/bash
.DEFAULT_GOAL := help

UV        ?= uv
RUN       := $(UV) run
DBT       := $(RUN) dbt
DBT_DIR   := dbt
TARGET    ?= dev
START     ?=
END       ?=
TF_DIR    := infra/terraform
COMPOSE   := docker compose

.PHONY: dq-demo-fail dq-reconcile dbt-unit dbt-guard help
help: ## Show this help
	@grep -hE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

## ---------- Python ----------
.PHONY: setup lint fmt typecheck test test-live
setup: ## Install Python deps (uv) and pre-commit hooks
	$(UV) sync --all-extras
	$(RUN) pre-commit install

lint: ## Ruff lint + format check
	$(RUN) ruff check src tests dags scripts
	$(RUN) ruff format --check src tests dags scripts

fmt: ## Auto-format Python
	$(RUN) ruff check --fix src tests dags scripts
	$(RUN) ruff format src tests dags scripts

typecheck: ## mypy strict on src/
	$(RUN) mypy

test: ## Unit + integration tests (no network)
	$(RUN) pytest -m "not live" --cov --cov-report=term

test-live: ## Live smoke tests against public APIs (RUN_LIVE=1)
	RUN_LIVE=1 $(RUN) pytest -m live

## ---------- Pipeline (no Airflow) ----------
.PHONY: ingest backfill load-duckdb load-bq bq-rehydrate export-marts demo demo-local demo-offline
YESTERDAY := $(shell python3 -c "import datetime as d;print(d.date.today()-d.timedelta(days=1))")
TODAY     := $(shell python3 -c "import datetime as d;print(d.date.today())")

ingest: ## Ingest yesterday (UTC) for prozorro + nbu
	$(RUN) psa ingest nbu --start $(YESTERDAY) --end $(TODAY)
	$(RUN) psa ingest prozorro --start $(YESTERDAY) --end $(TODAY)

backfill: ## Backfill START=YYYY-MM-DD END=YYYY-MM-DD (CLI path, no Airflow; see airflow-backfill)
	@test -n "$(START)" -a -n "$(END)" || (echo "usage: make backfill START=YYYY-MM-DD END=YYYY-MM-DD"; exit 1)
	$(RUN) psa backfill --start $(START) --end $(END)

load-duckdb: ## Load bronze into DuckDB raw (all partitions)
	$(RUN) psa load duckdb

load-bq: ## Load changed bronze partitions into BigQuery raw (load jobs, WRITE_TRUNCATE)
	$(RUN) psa load bigquery --changed-only

bq-rehydrate: ## Reload BigQuery raw from bronze [START= END=] (after Sandbox expiration)
	$(RUN) psa bq-rehydrate $(if $(START),--start $(START)) $(if $(END),--end $(END))

dbt-guard: ## Fail if any dbt node would run DML on BigQuery (parses the prod target offline)
	@# Parse only: no data is hashed, so a placeholder salt is fine here (prod builds require the secret).
	cd dbt && GCP_PROJECT_ID=$${GCP_PROJECT_ID:-guard-check} PII_SALT=$${PII_SALT:-parse-only-placeholder-salt-0123456789abcdef} $(RUN) dbt parse --target prod --target-path target_prod -q
	$(RUN) python scripts/check_bq_materializations.py dbt/target_prod/manifest.json

export-marts: ## Export aggregate + ops marts to dashboard/data (privacy and size guards)
	$(RUN) psa export-marts

DEMO_DAYS ?= 2
DEMO_MAX  ?= 200

demo: ## End-to-end on DuckDB from the live API (small window, no cloud account)
	$(RUN) psa ingest nbu --start $(shell python3 -c "import datetime as d;print(d.date.today()-d.timedelta(days=60))") --end $(TODAY)
	$(RUN) psa backfill --source prozorro --start $(shell python3 -c "import datetime as d;print(d.date.today()-d.timedelta(days=$(DEMO_DAYS)))") --end $(TODAY) --max-tenders $(DEMO_MAX)
	$(RUN) psa load duckdb
	$(MAKE) dbt-deps dbt-build TARGET=dev
	@# The test-trend mart reads dbt's own run results, which exist only after the first build.
	$(RUN) psa ops ingest-dbt-artifacts
	cd $(DBT_DIR) && $(DBT_ENV) $(DBT) build --target dev --select ops_dbt_test_trend -q
	$(RUN) python scripts/mart_counts.py

demo-offline: ## End-to-end on recorded fixtures (no network at all)
	$(RUN) python scripts/build_fixture_bronze.py --data-dir data/ci
	$(MAKE) dbt-deps dbt-build TARGET=ci
	DUCKDB_PATH=data/ci/psa_ci.duckdb $(RUN) python scripts/mart_counts.py

demo-local: demo ## Same as demo, without Airflow (kept for symmetry with the Airflow demo)

## ---------- dbt ----------
.PHONY: dbt-deps dbt-build dbt-ci dbt-docs sqlfluff
DBT_ENV := DBT_DUCKDB_PATH=$(if $(filter ci,$(TARGET)),$(CURDIR)/data/ci/psa_ci.duckdb,$(CURDIR)/data/warehouse/psa.duckdb)

dbt-deps: ## Install dbt packages
	cd $(DBT_DIR) && $(DBT) deps

# Unit tests run in dev and CI only (dbt's recommendation): they mock inputs, so prod adds nothing,
# and their fixed test salt would trip the prod PII_SALT guard.
dbt-build: ## dbt build TARGET=dev|ci|prod|prod_md
	cd $(DBT_DIR) && $(DBT_ENV) $(DBT) build --target $(TARGET) $(if $(filter prod prod_md,$(TARGET)),--exclude-resource-type unit_test)

dbt-ci: ## Fixture warehouse + snapshot replay + full dbt build with the SCD2 equivalence test
	$(RUN) python scripts/build_fixture_bronze.py --data-dir data/ci --replay-snapshots
	cd $(DBT_DIR) && DBT_DUCKDB_PATH=$(CURDIR)/data/ci/psa_ci.duckdb $(DBT) build --target ci --vars '{snapshot_replay: true}'

dq-demo-fail: ## Corrupt a copy of the CI warehouse; show that each planted defect is caught (needs dbt-ci)
	$(RUN) python scripts/dq_demo_fail.py

dq-reconcile: ## Bronze manifests vs DuckDB raw row counts -> ops.dq_results
	$(RUN) psa dq reconcile

dbt-unit: ## dbt unit tests only
	cd $(DBT_DIR) && $(DBT_ENV) $(DBT) test --select test_type:unit --target $(TARGET)

sqlfluff: ## Lint dbt SQL (dbt templater, CI target)
	mkdir -p data/ci
	DBT_DUCKDB_PATH=$(CURDIR)/data/ci/psa_ci.duckdb $(RUN) sqlfluff lint dbt/models dbt/tests dbt/snapshots

dbt-docs: ## Generate dbt docs
	cd $(DBT_DIR) && $(DBT_ENV) $(DBT) docs generate --target $(TARGET)

## ---------- Airflow ----------
.PHONY: up down logs
AIRFLOW_UID ?= $(shell id -u)
COMPOSE := AIRFLOW_UID=$(AIRFLOW_UID) docker compose
AIRFLOW_IMAGE := prozorro-spend-analytics/airflow:3.4.1
# Airflow's --to-date is inclusive (logical dates); END stays exclusive like everywhere else here.
END_INCL = $(shell python3 -c "import datetime as d;print(d.date.fromisoformat('$(END)')-d.timedelta(days=1))")

image: ## Build the Airflow image (Airflow 3.4.1 + psa + dbt venv)
	$(COMPOSE) build

up: ## Build and start Airflow (UI on http://localhost:8080, airflow/airflow)
	mkdir -p data/airflow/logs data/warehouse
	$(COMPOSE) up -d --build --wait
	$(COMPOSE) exec airflow-scheduler airflow dags list --output plain

down: ## Stop Airflow (keeps the metadata DB volume)
	$(COMPOSE) down

logs: ## Tail Airflow logs
	$(COMPOSE) logs -f --tail=100

test-dags: ## DAG integrity tests inside the Airflow image
	docker run --rm -e PYTHONDONTWRITEBYTECODE=1 -e AIRFLOW__CORE__DAGS_FOLDER=/opt/airflow/project/dags \
	  -e AIRFLOW__CORE__LOAD_EXAMPLES=false -v $(CURDIR):/opt/airflow/project:ro -w /opt/airflow/project \
	  --entrypoint bash $(AIRFLOW_IMAGE) -c "pip install -q --disable-pip-version-check pytest==9.2.0 && python -m pytest -p no:cacheprovider -q tests/dags"

unpause: ## Unpause all project DAGs (catchup starts from PSA_DAG_START_DATE)
	for d in prozorro_ingest nbu_fx_ingest warehouse_load dbt_build; do $(COMPOSE) exec airflow-scheduler airflow dags unpause $$d; done

airflow-backfill: ## Airflow backfill START=YYYY-MM-DD END=YYYY-MM-DD (END exclusive) for both ingestion DAGs
	@test -n "$(START)" -a -n "$(END)" || (echo "usage: make airflow-backfill START=YYYY-MM-DD END=YYYY-MM-DD"; exit 1)
	for d in nbu_fx_ingest prozorro_ingest; do $(COMPOSE) exec airflow-scheduler airflow backfill create --dag-id $$d \
	  --from-date $(START) --to-date $(END_INCL) --reprocess-behavior completed; done

trigger-range: ## Manual prozorro_ingest run for a range via params START=.. END=.. [MAX=N]
	@test -n "$(START)" -a -n "$(END)" || (echo "usage: make trigger-range START=YYYY-MM-DD END=YYYY-MM-DD"; exit 1)
	$(COMPOSE) exec airflow-scheduler airflow dags trigger prozorro_ingest \
	  --conf '{"start": "$(START)", "end": "$(END)"$(if $(MAX),$(comma) "max_tenders": $(MAX),)}'

comma := ,

## ---------- Terraform ----------
# Terraform and linters run from pinned images: nothing to install on the host. Plan/apply read the
# Application Default Credentials created by `gcloud auth application-default login`.
TF_IMAGE     := hashicorp/terraform:1.17.3
TFLINT_IMAGE := ghcr.io/terraform-linters/tflint:v0.66.0
TRIVY_IMAGE  := aquasec/trivy:0.77.0
TF_ABS       := $(CURDIR)/$(TF_DIR)
GCLOUD_DIR   ?= $(HOME)/.config/gcloud
TF           := docker run --rm -v $(TF_ABS):/w -w /w $(TF_IMAGE)
TF_AUTH      := docker run --rm -it -v $(TF_ABS):/w -w /w -v $(GCLOUD_DIR):/root/.config/gcloud:ro $(TF_IMAGE)
.PHONY: tf-init tf-plan tf-apply tf-check tf-fmt tf-validate tf-lint tf-scan
tf-fmt: ## terraform fmt
	$(TF) fmt -recursive

tf-validate: ## terraform fmt -check + validate (no credentials)
	$(TF) init -backend=false -input=false >/dev/null
	$(TF) fmt -check -recursive
	$(TF) validate

# `tflint --init` downloads the google ruleset through the GitHub API. Unauthenticated, shared CI
# runners hit its rate limit (403, 2026-12-20); CI passes its read-only GITHUB_TOKEN through.
tf-lint: ## tflint with the terraform and google rulesets
	docker run --rm -e GITHUB_TOKEN -v $(TF_ABS):/data -w /data --entrypoint sh $(TFLINT_IMAGE) -c "tflint --init && tflint --format compact"

tf-scan: ## trivy misconfiguration scan of the Terraform code
	docker run --rm -v $(TF_ABS):/src $(TRIVY_IMAGE) config --quiet --exit-code 1 /src

tf-check: tf-validate tf-lint tf-scan ## All offline Terraform checks (CI)

tf-init: ## terraform init with local state (needs ADC)
	$(TF_AUTH) init -input=false

tf-plan: ## terraform plan -out=tfplan (needs infra/terraform/terraform.tfvars and ADC)
	$(TF_AUTH) plan -input=false -out=tfplan

tf-apply: ## terraform apply of the saved plan (owner runs it)
	$(TF_AUTH) apply tfplan

## ---------- Dashboard ----------
# Legacy open-source Evidence 40.1.8 pinned through the template's lockfile (ADR-0012).
EVIDENCE := cd dashboard && export SEND_ANONYMOUS_USAGE_STATS=no &&
.PHONY: dashboard-install dashboard-dev dashboard-build dashboard-screenshots dashboard-gif
dashboard-install: ## npm ci for the dashboard (exact lockfile)
	$(EVIDENCE) npm ci

dashboard-dev: ## Evidence dev server on the exported Parquet (run export-marts first)
	$(EVIDENCE) npm run sources && npm run dev

dashboard-build: ## Static build into dashboard/build (fails on any query error)
	$(EVIDENCE) npm run sources:strict && npm run build:strict

dashboard-screenshots: ## PNG of every page into docs/img/ (needs dashboard-build)
	uv run --with playwright python scripts/screenshot_dashboard.py

dashboard-gif: ## Animated tour into docs/img/dashboard-tour.gif (needs dashboard-build)
	uv run --with playwright --with pillow python scripts/dashboard_gif.py

## ---------- Security ----------
.PHONY: secrets-scan
secrets-scan: ## gitleaks over the whole git history (Docker)
	docker run --rm -v "$(CURDIR):/repo:ro" zricethezav/gitleaks:v8.30.0 git /repo --no-banner

## ---------- Housekeeping ----------
.PHONY: clean
clean: ## Remove caches and build artifacts (keeps data/)
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml dbt/target dbt/logs
