"""Runtime configuration from environment variables (see .env.example)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_OPT_FIELDS = "procurementMethodType,status,tenderID"


class Settings(BaseSettings):
    """All knobs live here; every field is documented in .env.example."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Prozorro -----------------------------------------------------------------
    prozorro_base_url: str = "https://public.api.openprocurement.org/api/2.5"
    prozorro_rps: float = Field(default=5.0, gt=0, le=10)
    prozorro_page_limit: int = Field(default=1000, ge=1, le=1000)
    prozorro_opt_fields: str = DEFAULT_OPT_FIELDS
    prozorro_max_tenders_per_window: int | None = None
    prozorro_method_types: str = ""  # comma list; empty = all methods
    # Deterministic sample of tender ids in percent (ADR-009). 100 = everything.
    prozorro_sample_pct: float = Field(default=100.0, gt=0, le=100)
    prozorro_max_retries: int = 6
    prozorro_circuit_breaker_threshold: int = 10
    prozorro_timeout_s: float = 30.0
    prozorro_detail_workers: int = Field(default=1, ge=1, le=2)

    # --- NBU ----------------------------------------------------------------------
    nbu_base_url: str = "https://bank.gov.ua"
    nbu_currencies: str = "USD,EUR"

    # --- Storage ------------------------------------------------------------------
    data_dir: Path = Path("data")
    duckdb_path: Path = Path("data/warehouse/psa.duckdb")

    # --- BigQuery / MotherDuck ----------------------------------------------------
    gcp_project_id: str | None = None
    bq_location: str = "EU"
    bq_raw_dataset: str = "raw"
    bq_ops_dataset: str = "ops"
    bq_marts_dataset: str = "marts"
    # partition: load job per partition into table$<day_num>; table: whole-table truncate fallback.
    bq_load_mode: Literal["partition", "table"] = "partition"
    google_application_credentials: str | None = None
    motherduck_token: str | None = None

    # --- Alerts -------------------------------------------------------------------
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None

    # --- Privacy & quality --------------------------------------------------------
    pii_salt: str = "change-me"
    quarantine_max_share: float = Field(default=0.01, ge=0, le=1)

    # Generic project identifier; set USER_AGENT to include your public repo URL.
    user_agent: str = "prozorro-spend-analytics/0.1 (open-source portfolio pipeline)"

    @field_validator("prozorro_max_tenders_per_window", mode="before")
    @classmethod
    def _empty_to_none(cls, v: object) -> object:
        return None if v in ("", None) else v

    @property
    def nbu_currency_list(self) -> list[str]:
        return [c.strip().upper() for c in self.nbu_currencies.split(",") if c.strip()]

    @property
    def method_type_filter(self) -> set[str]:
        return {m.strip() for m in self.prozorro_method_types.split(",") if m.strip()}

    @property
    def bronze_dir(self) -> Path:
        return self.data_dir / "bronze"

    @property
    def quarantine_dir(self) -> Path:
        return self.data_dir / "quarantine"

    @property
    def ops_dir(self) -> Path:
        return self.data_dir / "ops"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
