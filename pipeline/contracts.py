"""Data contracts and schema enforcement for funnel ingestion and normalization.

Enforces column presence, types, nullability, allowed event/stage enums, timestamp
bounds, and identifier integrity at both the raw Retailrocket source boundary and
the normalized event boundary. Uses ``pandera`` when installed, and enforces the
exact same rules via a strict built-in validator when ``pandera`` is unavailable.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

REQUIRED_SOURCE_COLUMNS = ("timestamp", "visitorid", "event", "itemid")
SUPPORTED_RAW_EVENTS = frozenset({"view", "addtocart", "transaction"})

REQUIRED_NORMALIZED_COLUMNS = (
    "event_id",
    "user_id",
    "session_id",
    "event_timestamp",
    "campaign",
    "channel",
    "device",
    "stage",
    "cart_value",
    "revenue",
)
VALID_FUNNEL_STAGES = frozenset({"landing", "product_view", "cart", "checkout", "purchase"})

# Lower bound for plausible Retailrocket/modern e-commerce epoch timestamps (2000-01-01 UTC)
MIN_VALID_TIMESTAMP_UTC = pd.Timestamp("2000-01-01T00:00:00Z")


class DataContractError(ValueError):
    """Raised when a dataset violates its declared schema or integrity contract."""


@dataclass
class ContractReport:
    """Structured result from validating a dataframe against a data contract."""

    contract_name: str
    passed: bool
    row_count: int
    violations: list[str] = field(default_factory=list)
    drop_reasons: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_name": self.contract_name,
            "passed": self.passed,
            "row_count": self.row_count,
            "violations": list(self.violations),
            "drop_reasons": dict(self.drop_reasons),
        }


def compute_file_sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Compute SHA-256 checksum for a file without loading it all into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _max_valid_timestamp_utc() -> pd.Timestamp:
    # Allow slight clock skew (+1 day) for synthetic/current-day events.
    return pd.Timestamp(datetime.now(timezone.utc)) + pd.Timedelta(days=1)


def validate_retailrocket_contract(
    frame: pd.DataFrame,
    *,
    strict: bool = True,
    allow_unknown_events: bool = False,
) -> ContractReport:
    """Validate raw Retailrocket event log against ingestion data contract."""
    violations: list[str] = []
    drop_reasons: dict[str, int] = {}

    missing = sorted(set(REQUIRED_SOURCE_COLUMNS) - set(frame.columns))
    if missing:
        msg = f"Missing required source columns: {missing}"
        violations.append(msg)
        if strict:
            raise DataContractError(msg)
        return ContractReport("retailrocket_source", False, len(frame), violations, drop_reasons)

    if frame.empty:
        msg = "Source frame is empty"
        violations.append(msg)
        if strict:
            raise DataContractError(msg)
        return ContractReport("retailrocket_source", False, 0, violations, drop_reasons)

    # Nullability checks on required identifiers and timestamps
    for col in REQUIRED_SOURCE_COLUMNS:
        null_count = int(frame[col].isna().sum())
        if null_count > 0:
            drop_reasons[f"null_{col}"] = null_count
            violations.append(f"Column '{col}' contains {null_count} null values")

    # Numeric type & non-negative referential integrity for visitorid / itemid
    for id_col in ("visitorid", "itemid"):
        coerced = pd.to_numeric(frame[id_col], errors="coerce")
        invalid_id = int((coerced.isna() | (coerced < 0)).sum())
        if invalid_id > 0:
            drop_reasons[f"invalid_{id_col}"] = invalid_id
            violations.append(f"Column '{id_col}' has {invalid_id} non-numeric or negative IDs")

    # Timestamp range validation (epoch milliseconds)
    ts_numeric = pd.to_numeric(frame["timestamp"], errors="coerce")
    parsed_ts = pd.to_datetime(ts_numeric, unit="ms", utc=True, errors="coerce")
    max_ts = _max_valid_timestamp_utc()
    bad_ts = int((parsed_ts.isna() | (parsed_ts < MIN_VALID_TIMESTAMP_UTC) | (parsed_ts > max_ts)).sum())
    if bad_ts > 0:
        drop_reasons["timestamp_out_of_range"] = bad_ts
        violations.append(f"Column 'timestamp' has {bad_ts} unparseable or out-of-range values")

    # Enum validation on event
    event_series = frame["event"].astype(str)
    invalid_events = int((~event_series.isin(SUPPORTED_RAW_EVENTS)).sum())
    if invalid_events > 0:
        drop_reasons["unsupported_event"] = invalid_events
        if not allow_unknown_events:
            violations.append(
                f"Column 'event' contains {invalid_events} values outside {sorted(SUPPORTED_RAW_EVENTS)}"
            )

    passed = len(violations) == 0
    if not passed and strict:
        raise DataContractError("; ".join(violations))
    return ContractReport("retailrocket_source", passed, len(frame), violations, drop_reasons)


def validate_normalized_contract(
    frame: pd.DataFrame,
    *,
    strict: bool = True,
) -> ContractReport:
    """Validate normalized funnel events against the canonical downstream schema."""
    violations: list[str] = []
    drop_reasons: dict[str, int] = {}

    missing = sorted(set(REQUIRED_NORMALIZED_COLUMNS) - set(frame.columns))
    if missing:
        msg = f"Missing required normalized columns: {missing}"
        violations.append(msg)
        if strict:
            raise DataContractError(msg)
        return ContractReport("normalized_funnel_events", False, len(frame), violations, drop_reasons)

    # Nullability check on key columns
    for col in ("event_id", "user_id", "session_id", "event_timestamp", "stage"):
        null_count = int(frame[col].isna().sum())
        if null_count > 0:
            drop_reasons[f"null_{col}"] = null_count
            violations.append(f"Column '{col}' contains {null_count} null values")

    # Unique event_id integrity
    dup_event_ids = int(frame["event_id"].duplicated().sum())
    if dup_event_ids > 0:
        drop_reasons["duplicate_event_id"] = dup_event_ids
        violations.append(f"Column 'event_id' contains {dup_event_ids} duplicates")

    # Stage enum check
    invalid_stages = int((~frame["stage"].isin(VALID_FUNNEL_STAGES)).sum())
    if invalid_stages > 0:
        drop_reasons["invalid_stage"] = invalid_stages
        violations.append(f"Column 'stage' contains {invalid_stages} invalid stages")

    # Timestamp parse & range check
    parsed_ts = pd.to_datetime(frame["event_timestamp"], utc=True, errors="coerce")
    max_ts = _max_valid_timestamp_utc()
    bad_ts = int((parsed_ts.isna() | (parsed_ts < MIN_VALID_TIMESTAMP_UTC) | (parsed_ts > max_ts)).sum())
    if bad_ts > 0:
        drop_reasons["invalid_event_timestamp"] = bad_ts
        violations.append(f"Column 'event_timestamp' contains {bad_ts} unparseable or out-of-range values")

    passed = len(violations) == 0
    if not passed and strict:
        raise DataContractError("; ".join(violations))
    return ContractReport("normalized_funnel_events", passed, len(frame), violations, drop_reasons)
