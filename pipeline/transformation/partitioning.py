"""Date-partitioned event storage for incremental processing.

Splits normalized/cleaned funnel events into immutable UTC day partitions
(``event_date=YYYY-MM-DD/events.csv``) and skips rewriting partitions whose
content hash has not changed unless ``mode='backfill'``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd


def _frame_sha256(frame: pd.DataFrame) -> str:
    payload = frame.to_csv(index=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class PartitionWriteSummary:
    """Summary of an incremental or backfill partition write operation."""

    partitions_dir: Path
    total_partitions: int = 0
    written_partitions: list[str] = field(default_factory=list)
    skipped_partitions: list[str] = field(default_factory=list)
    partition_hashes: dict[str, str] = field(default_factory=dict)


def write_date_partitions(
    frame: pd.DataFrame,
    partitions_dir: Path,
    *,
    timestamp_col: str = "event_timestamp",
    existing_hashes: dict[str, str] | None = None,
    mode: str = "incremental",
) -> PartitionWriteSummary:
    """Write events partitioned by UTC date, skipping unchanged partitions in incremental mode."""
    summary = PartitionWriteSummary(partitions_dir=partitions_dir)
    if frame.empty:
        return summary

    known = existing_hashes or {}
    working = frame.copy()
    parsed = pd.to_datetime(working[timestamp_col], utc=True, errors="coerce")
    working = working.loc[parsed.notna()].copy()
    working["_event_date"] = parsed.loc[parsed.notna()].dt.strftime("%Y-%m-%d")

    partitions_dir.mkdir(parents=True, exist_ok=True)
    for event_date, group in working.groupby("_event_date", sort=True):
        summary.total_partitions += 1
        partition_df = group.drop(columns=["_event_date"]).reset_index(drop=True)
        digest = _frame_sha256(partition_df)
        summary.partition_hashes[str(event_date)] = digest

        partition_file = partitions_dir / f"event_date={event_date}" / "events.csv"
        if mode == "incremental" and known.get(str(event_date)) == digest and partition_file.exists():
            summary.skipped_partitions.append(str(event_date))
            continue

        partition_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = partition_file.with_suffix(".tmp")
        partition_df.to_csv(tmp, index=False)
        tmp.replace(partition_file)
        summary.written_partitions.append(str(event_date))

    return summary
