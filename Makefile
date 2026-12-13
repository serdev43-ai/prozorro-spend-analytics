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

.PHONY: help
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
.PHONY: ingest backfill load-duckdb load-bq bq-rehydrate export-marts demo demo-local
ingest: ## Ingest yesterday (UTC) for prozorro + nbu
	@echo "TODO phase 2"

backfill: ## Backfill START=YYYY-MM-DD END=YYYY-MM-DD
	@echo "TODO phase 2"

load-duckdb: ## Load bronze into DuckDB raw
	@echo "TODO phase 3"

load-bq: ## Load bronze into BigQuery raw
	@echo "TODO phase 6"

bq-rehydrate: ## Reload BigQuery raw START= END= from bronze
	@echo "TODO phase 6"

export-marts: ## Export aggregate marts to dashboard/data
	@echo "TODO phase 8"

demo: ## End-to-end demo on DuckDB (no cloud)
	@echo "TODO phase 3"

demo-local: demo ## Same as demo, without Airflow

## ---------- dbt ----------
.PHONY: dbt-deps dbt-build dbt-docs
dbt-deps: ## Install dbt packages
	@echo "TODO phase 3"

dbt-build: ## dbt build TARGET=dev|ci|prod|prod_md
	@echo "TODO phase 3"

dbt-docs: ## Generate dbt docs
	@echo "TODO phase 3"

## ---------- Airflow ----------
.PHONY: up down logs
up: ## Build and start Airflow (Docker Compose)
	@echo "TODO phase 5"

down: ## Stop Airflow
	@echo "TODO phase 5"

logs: ## Tail Airflow logs
	@echo "TODO phase 5"

## ---------- Terraform ----------
.PHONY: tf-init tf-plan tf-apply
tf-init: ## terraform init
	@echo "TODO phase 6"

tf-plan: ## terraform plan
	@echo "TODO phase 6"

tf-apply: ## terraform apply (asks for confirmation)
	@echo "TODO phase 6"

## ---------- Dashboard ----------
.PHONY: dashboard-dev
dashboard-dev: ## Run Evidence dev server
	@echo "TODO phase 8"

## ---------- Housekeeping ----------
.PHONY: clean
clean: ## Remove caches and build artifacts (keeps data/)
	rm -rf .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage coverage.xml dbt/target dbt/logs
