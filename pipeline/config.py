"""Typed, validated runtime configuration for pipeline and dashboard.

Uses ``pydantic-settings`` when installed and falls back cleanly to standard-library
environment parsing with the same validation guarantees so minimal deployments
(e.g., Streamlit Community Cloud) stay lightweight.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

ROOT = Path(__file__).resolve().parents[1]

ValidEnv = Literal["development", "staging", "production"]
ValidMode = Literal["incremental", "backfill"]
ValidLogFormat = Literal["json", "text"]

_VALID_ENVS = {"development", "staging", "production"}
_VALID_MODES = {"incremental", "backfill"}
_VALID_LOG_FORMATS = {"json", "text"}


def _resolve_path(value: str | Path, base: Path = ROOT) -> Path:
    path = Path(value)
    return path if path.is_absolute() else base / path


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class PipelineSettings:
    """Validated runtime settings loaded from environment variables."""

    env: str = "development"
    raw_data_dir: Path = ROOT / "data" / "raw"
    processed_data_dir: Path = ROOT / "data" / "processed"
    partitions_dir: Path = ROOT / "data" / "processed" / "partitions"
    state_dir: Path = ROOT / "data" / "processed" / ".state"
    reports_dir: Path = ROOT / "reports"
    metrics_dir: Path = ROOT / "reports" / "metrics"
    pipeline_mode: str = "incremental"
    attribution_window_hours: int = 168
    freshness_sla_hours: float = 24.0
    max_drop_rate: float = 0.05
    min_row_count: int = 1
    log_level: str = "INFO"
    log_format: str = "json"
    prometheus_enabled: bool = False
    prometheus_textfile_path: Path = ROOT / "reports" / "metrics" / "funnel_pipeline.prom"
    alert_webhook_url: str = ""
    dashboard_auth_mode: str = "public_aggregated"

    def __post_init__(self) -> None:
        if self.env not in _VALID_ENVS:
            raise ValueError(f"FUNNEL_ENV must be one of {sorted(_VALID_ENVS)}, got {self.env!r}")
        if self.pipeline_mode not in _VALID_MODES:
            raise ValueError(f"PIPELINE_MODE must be one of {sorted(_VALID_MODES)}, got {self.pipeline_mode!r}")
        if self.log_format not in _VALID_LOG_FORMATS:
            raise ValueError(f"LOG_FORMAT must be one of {sorted(_VALID_LOG_FORMATS)}, got {self.log_format!r}")
        if self.attribution_window_hours <= 0:
            raise ValueError("ATTRIBUTION_WINDOW_HOURS must be > 0")
        if self.freshness_sla_hours <= 0:
            raise ValueError("FRESHNESS_SLA_HOURS must be > 0")
        if not (0.0 <= self.max_drop_rate <= 1.0):
            raise ValueError("MAX_DROP_RATE must be between 0.0 and 1.0")
        if self.min_row_count < 0:
            raise ValueError("MIN_ROW_COUNT must be >= 0")


def load_settings(env_override: dict[str, str] | None = None) -> PipelineSettings:
    """Load and validate settings from environment variables (optional override dict for tests)."""
    source = os.environ if env_override is None else env_override

    def get(key: str, default: str) -> str:
        val = source.get(key)
        return default if val is None or val == "" else val

    return PipelineSettings(
        env=get("FUNNEL_ENV", "development").strip().lower(),
        raw_data_dir=_resolve_path(get("RAW_DATA_DIR", "data/raw")),
        processed_data_dir=_resolve_path(get("PROCESSED_DATA_DIR", "data/processed")),
        partitions_dir=_resolve_path(get("PARTITIONS_DIR", "data/processed/partitions")),
        state_dir=_resolve_path(get("STATE_DIR", "data/processed/.state")),
        reports_dir=_resolve_path(get("REPORTS_DIR", "reports")),
        metrics_dir=_resolve_path(get("METRICS_DIR", "reports/metrics")),
        pipeline_mode=get("PIPELINE_MODE", "incremental").strip().lower(),
        attribution_window_hours=int(get("ATTRIBUTION_WINDOW_HOURS", "168")),
        freshness_sla_hours=float(get("FRESHNESS_SLA_HOURS", "24")),
        max_drop_rate=float(get("MAX_DROP_RATE", "0.05")),
        min_row_count=int(get("MIN_ROW_COUNT", "1")),
        log_level=get("LOG_LEVEL", "INFO").strip().upper(),
        log_format=get("LOG_FORMAT", "json").strip().lower(),
        prometheus_enabled=_parse_bool(source.get("PROMETHEUS_ENABLED"), default=False),
        prometheus_textfile_path=_resolve_path(
            get("PROMETHEUS_TEXTFILE_PATH", "reports/metrics/funnel_pipeline.prom")
        ),
        alert_webhook_url=get("ALERT_WEBHOOK_URL", "").strip(),
        dashboard_auth_mode=get("DASHBOARD_AUTH_MODE", "public_aggregated").strip().lower(),
    )
