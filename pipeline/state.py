"""Idempotency state store and content-hash watermark tracking.

Prevents accidental double-counting when the pipeline is re-run on identical
input by tracking processed source SHA-256 hashes and partition checksums along
with deterministic ``run_id`` metadata.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def generate_run_id() -> str:
    """Create a sortable, unique pipeline run identifier."""
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"run-{ts}-{uuid.uuid4().hex[:8]}"


@dataclass
class RunState:
    """Persisted watermark and content-hash registry."""

    last_run_id: str | None = None
    last_completed_at_utc: str | None = None
    last_source_sha256: str | None = None
    processed_partitions: dict[str, str] = field(default_factory=dict)

    def should_skip_source(self, source_sha256: str, *, mode: str = "incremental") -> bool:
        """Return True when incremental mode sees an already-processed identical input."""
        if mode == "backfill":
            return False
        return bool(self.last_source_sha256 and self.last_source_sha256 == source_sha256)

    def to_dict(self) -> dict[str, Any]:
        return {
            "last_run_id": self.last_run_id,
            "last_completed_at_utc": self.last_completed_at_utc,
            "last_source_sha256": self.last_source_sha256,
            "processed_partitions": dict(sorted(self.processed_partitions.items())),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunState:
        return cls(
            last_run_id=data.get("last_run_id"),
            last_completed_at_utc=data.get("last_completed_at_utc"),
            last_source_sha256=data.get("last_source_sha256"),
            processed_partitions=dict(data.get("processed_partitions") or {}),
        )


def load_run_state(state_file: Path) -> RunState:
    """Load persisted run state, returning an empty state if not yet created."""
    if not state_file.exists():
        return RunState()
    raw = json.loads(state_file.read_text(encoding="utf-8"))
    return RunState.from_dict(raw)


def save_run_state(state_file: Path, state: RunState) -> Path:
    """Atomically write run state JSON to disk."""
    state_file.parent.mkdir(parents=True, exist_ok=True)
    tmp = state_file.with_suffix(".tmp")
    tmp.write_text(json.dumps(state.to_dict(), indent=2) + "\n", encoding="utf-8")
    tmp.replace(state_file)
    return state_file
