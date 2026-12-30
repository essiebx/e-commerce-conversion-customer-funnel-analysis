"""Structured logging, Prometheus-compatible metrics, and alert hooks."""

from __future__ import annotations

import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class _JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "structured_fields", None)
        if isinstance(extra, dict):
            payload.update(extra)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def get_logger(name: str = "funnel_pipeline", *, level: str = "INFO", log_format: str = "json") -> logging.Logger:
    """Return a configured logger emitting JSON lines (or plain text if requested)."""
    logger = logging.getLogger(name)
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        if log_format == "json":
            handler.setFormatter(_JsonFormatter())
        else:
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        logger.addHandler(handler)
        logger.propagate = False
    return logger


def log_event(logger: logging.Logger, message: str, *, level: str = "INFO", **fields: Any) -> None:
    """Emit a log message with structured key-value context."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logger.log(numeric_level, message, extra={"structured_fields": fields})


@dataclass
class PipelineMetrics:
    """Collects counters/gauges and exports Prometheus textfile format."""

    run_id: str
    rows_in: int = 0
    rows_out: int = 0
    drop_reasons: dict[str, int] = field(default_factory=dict)
    funnel_stage_users: dict[str, int] = field(default_factory=dict)
    freshness_age_hours: float = 0.0
    duration_seconds: float = 0.0
    status: str = "running"
    alerts: list[dict[str, Any]] = field(default_factory=list)
    _started_at: float = field(default_factory=time.monotonic, repr=False)

    def record_drop(self, reason: str, count: int) -> None:
        if count > 0:
            self.drop_reasons[reason] = self.drop_reasons.get(reason, 0) + int(count)

    @property
    def total_dropped(self) -> int:
        return sum(self.drop_reasons.values())

    @property
    def drop_rate(self) -> float:
        if self.rows_in <= 0:
            return 0.0
        return self.total_dropped / self.rows_in

    def finish(self, status: str = "success") -> None:
        self.duration_seconds = round(max(time.monotonic() - self._started_at, 0.0), 4)
        self.status = status

    def evaluate_alerts(
        self,
        *,
        max_drop_rate: float = 0.05,
        min_row_count: int = 1,
        freshness_sla_hours: float = 24.0,
    ) -> list[dict[str, Any]]:
        """Evaluate DQ, row-count drift, and freshness SLA alert conditions."""
        alerts: list[dict[str, Any]] = []
        if self.rows_out < min_row_count:
            alerts.append(
                {
                    "severity": "critical",
                    "code": "LOW_ROW_COUNT",
                    "message": f"rows_out={self.rows_out} is below min_row_count={min_row_count}",
                }
            )
        if self.rows_in > 0 and self.drop_rate > max_drop_rate:
            alerts.append(
                {
                    "severity": "warning",
                    "code": "HIGH_DROP_RATE",
                    "message": f"drop_rate={self.drop_rate:.4f} exceeds max_drop_rate={max_drop_rate:.4f}",
                }
            )
        if self.freshness_age_hours > freshness_sla_hours:
            alerts.append(
                {
                    "severity": "critical",
                    "code": "FRESHNESS_SLA_BREACH",
                    "message": (
                        f"freshness_age_hours={self.freshness_age_hours:.2f} "
                        f"exceeds SLA={freshness_sla_hours:.2f}h"
                    ),
                }
            )
        self.alerts = alerts
        return alerts

    def to_prometheus_text(self) -> str:
        """Render metrics in standard Prometheus text exposition format."""
        lines = [
            "# HELP funnel_pipeline_rows_in_total Input rows ingested in pipeline run.",
            "# TYPE funnel_pipeline_rows_in_total counter",
            f'funnel_pipeline_rows_in_total{{run_id="{self.run_id}"}} {self.rows_in}',
            "# HELP funnel_pipeline_rows_out_total Output rows emitted in pipeline run.",
            "# TYPE funnel_pipeline_rows_out_total counter",
            f'funnel_pipeline_rows_out_total{{run_id="{self.run_id}"}} {self.rows_out}',
            "# HELP funnel_pipeline_duration_seconds Wall-clock duration of pipeline run.",
            "# TYPE funnel_pipeline_duration_seconds gauge",
            f'funnel_pipeline_duration_seconds{{run_id="{self.run_id}"}} {self.duration_seconds}',
            "# HELP funnel_pipeline_freshness_age_hours Age of latest report manifest in hours.",
            "# TYPE funnel_pipeline_freshness_age_hours gauge",
            f"funnel_pipeline_freshness_age_hours {self.freshness_age_hours:.4f}",
            "# HELP funnel_pipeline_rows_dropped_total Rows dropped grouped by reason.",
            "# TYPE funnel_pipeline_rows_dropped_total counter",
        ]
        for reason, count in sorted(self.drop_reasons.items()):
            safe_reason = reason.replace('"', "")
            lines.append(f'funnel_pipeline_rows_dropped_total{{reason="{safe_reason}"}} {count}')

        lines.extend(
            [
                "# HELP funnel_stage_users Unique users per chronological funnel stage.",
                "# TYPE funnel_stage_users gauge",
            ]
        )
        for stage, users in sorted(self.funnel_stage_users.items()):
            safe_stage = stage.replace('"', "")
            lines.append(f'funnel_stage_users{{stage="{safe_stage}"}} {users}')

        return "\n".join(lines) + "\n"

    def write_prometheus_textfile(self, destination: Path) -> Path:
        """Atomically write Prometheus textfile metrics to disk."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        tmp = destination.with_suffix(".tmp")
        tmp.write_text(self.to_prometheus_text(), encoding="utf-8")
        tmp.replace(destination)
        return destination
