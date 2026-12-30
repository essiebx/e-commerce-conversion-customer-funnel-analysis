"""Freshness SLA evaluation for published funnel report artifacts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class FreshnessStatus:
    """Result of evaluating ``manifest.json`` against a freshness SLO."""

    is_stale: bool
    age_hours: float | None
    sla_hours: float
    generated_at_utc: str | None
    message: str


def check_freshness(
    manifest: dict[str, Any] | None,
    *,
    sla_hours: float = 24.0,
    now_utc: datetime | None = None,
) -> FreshnessStatus:
    """Return whether the report manifest is within the configured freshness SLA."""
    if not manifest or not manifest.get("generated_at_utc"):
        return FreshnessStatus(
            is_stale=True,
            age_hours=None,
            sla_hours=sla_hours,
            generated_at_utc=None,
            message="Report manifest is missing 'generated_at_utc'. Data freshness cannot be verified.",
        )

    raw_ts = str(manifest["generated_at_utc"])
    try:
        generated_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
        if generated_dt.tzinfo is None:
            generated_dt = generated_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return FreshnessStatus(
            is_stale=True,
            age_hours=None,
            sla_hours=sla_hours,
            generated_at_utc=raw_ts,
            message=f"Report manifest has an invalid timestamp: {raw_ts!r}.",
        )

    reference_now = now_utc or datetime.now(timezone.utc)
    if reference_now.tzinfo is None:
        reference_now = reference_now.replace(tzinfo=timezone.utc)

    age_hours = max((reference_now - generated_dt).total_seconds() / 3600.0, 0.0)
    is_stale = age_hours > sla_hours
    if is_stale:
        message = (
            f"STALE DATA — reports were generated {age_hours:.1f}h ago "
            f"(SLA: <= {sla_hours:.0f}h). Last refresh: {generated_dt.strftime('%Y-%m-%d %H:%M UTC')}."
        )
    else:
        message = (
            f"Fresh — generated {age_hours:.1f}h ago "
            f"(SLA: <= {sla_hours:.0f}h)."
        )

    return FreshnessStatus(
        is_stale=is_stale,
        age_hours=round(age_hours, 2),
        sla_hours=sla_hours,
        generated_at_utc=generated_dt.isoformat(),
        message=message,
    )
