"""Daily DAG orchestration for the e-commerce conversion funnel pipeline.

Defines the canonical stage sequence:
    extract -> validate -> transform -> funnel -> report -> publish

Can be invoked directly as a CLI (including from cron, GitHub Actions, or Docker),
and is structured as cleanly separable callables for Airflow PythonOperator,
Prefect ``@flow``/``@task``, or Dagster ``@op``/``@job`` adapters.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.config import PipelineSettings, load_settings
from pipeline.contracts import (
    compute_file_sha256,
    validate_normalized_contract,
    validate_retailrocket_contract,
)
from pipeline.freshness import check_freshness
from pipeline.ingestion.extract import extract_source
from pipeline.observability import PipelineMetrics, get_logger, log_event
from pipeline.state import generate_run_id, load_run_state, save_run_state
from pipeline.transformation.clean_data import clean_funnel_data
from pipeline.transformation.partitioning import write_date_partitions
from pipeline.transformation.transform_data import transform_retailrocket

DAG_SCHEDULE_CRON = "0 6 * * *"
DAG_STAGES = ("extract", "validate", "transform", "funnel", "report", "publish")


@dataclass
class DagRunResult:
    """Outcome summary returned by ``run_daily_dag``."""

    run_id: str
    mode: str
    skipped: bool
    source_sha256: str | None
    rows_in: int
    rows_out: int
    partitions_written: int
    partitions_skipped: int
    alerts: list[dict[str, Any]]
    status: str


def run_daily_dag(
    *,
    events_file: Path | None = None,
    mode: str = "incremental",
    dry_run: bool = False,
    settings: PipelineSettings | None = None,
) -> DagRunResult:
    """Execute the daily funnel DAG with contract enforcement, idempotency, and observability."""
    cfg = settings or load_settings()
    run_id = generate_run_id()
    logger = get_logger("funnel_dag", level=cfg.log_level, log_format=cfg.log_format)
    metrics = PipelineMetrics(run_id=run_id)
    state_file = cfg.state_dir / "runs.json"
    state = load_run_state(state_file)

    log_event(logger, "Starting daily funnel DAG", run_id=run_id, mode=mode, dry_run=dry_run, stages=list(DAG_STAGES))

    # Stage 1: extract
    source = extract_source(events_file, cfg.raw_data_dir)
    source_sha256 = compute_file_sha256(source)
    log_event(logger, "Stage extract complete", run_id=run_id, source=str(source), sha256=source_sha256)

    if state.should_skip_source(source_sha256, mode=mode):
        metrics.finish(status="skipped_idempotent")
        log_event(
            logger,
            "Skipping pipeline run: source checksum already processed",
            run_id=run_id,
            sha256=source_sha256,
            last_run_id=state.last_run_id,
        )
        return DagRunResult(
            run_id=run_id,
            mode=mode,
            skipped=True,
            source_sha256=source_sha256,
            rows_in=0,
            rows_out=0,
            partitions_written=0,
            partitions_skipped=0,
            alerts=[],
            status="skipped_idempotent",
        )

    if dry_run:
        metrics.finish(status="dry_run")
        log_event(logger, "Dry run complete; no artifacts written", run_id=run_id, sha256=source_sha256)
        return DagRunResult(
            run_id=run_id,
            mode=mode,
            skipped=False,
            source_sha256=source_sha256,
            rows_in=0,
            rows_out=0,
            partitions_written=0,
            partitions_skipped=0,
            alerts=[],
            status="dry_run",
        )

    # Stage 2: validate (raw contract)
    import pandas as pd

    raw_frame = pd.read_csv(source)
    metrics.rows_in = len(raw_frame)
    source_contract = validate_retailrocket_contract(raw_frame, strict=True)
    log_event(logger, "Stage validate complete", run_id=run_id, contract=source_contract.to_dict())

    # Stage 3: transform + clean + partition
    normalized_path = cfg.processed_data_dir / "ecommerce_funnel_events_normalized.csv"
    clean_path = cfg.processed_data_dir / "ecommerce_funnel_events_clean.csv"
    transform_retailrocket(source, normalized_path)
    clean_df, quality_df = clean_funnel_data(normalized_path, clean_path)
    norm_contract = validate_normalized_contract(clean_df, strict=True)
    metrics.rows_out = len(clean_df)
    for reason, count in norm_contract.drop_reasons.items():
        metrics.record_drop(reason, count)

    if not quality_df.empty:
        excluded = int(quality_df.iloc[0].get("excluded_rows", 0))
        if excluded > 0:
            metrics.record_drop("cleaning_excluded", excluded)

    part_summary = write_date_partitions(
        clean_df,
        cfg.partitions_dir,
        existing_hashes=state.processed_partitions,
        mode=mode,
    )
    log_event(
        logger,
        "Stage transform complete",
        run_id=run_id,
        clean_rows=len(clean_df),
        partitions_written=len(part_summary.written_partitions),
        partitions_skipped=len(part_summary.skipped_partitions),
    )

    # Stage 4: funnel metrics (chronological counts)
    from scripts.analytics_engine import compute_chronological_funnel

    funnel_df = compute_chronological_funnel(clean_df)
    for _, row in funnel_df.iterrows():
        metrics.funnel_stage_users[str(row["stage"])] = int(row["users"])
    log_event(logger, "Stage funnel complete", run_id=run_id, stages=metrics.funnel_stage_users)

    # Stage 5: report generation
    import json

    manifest_path = cfg.reports_dir / "manifest.json"
    if manifest_path.exists():
        manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
        freshness = check_freshness(manifest_data, sla_hours=cfg.freshness_sla_hours)
        metrics.freshness_age_hours = freshness.age_hours or 0.0

    # Stage 6: publish state & metrics
    alerts = metrics.evaluate_alerts(
        max_drop_rate=cfg.max_drop_rate,
        min_row_count=cfg.min_row_count,
        freshness_sla_hours=cfg.freshness_sla_hours,
    )
    metrics.finish(status="success")
    if cfg.prometheus_enabled:
        metrics.write_prometheus_textfile(cfg.prometheus_textfile_path)

    state.last_run_id = run_id
    state.last_completed_at_utc = datetime.now(timezone.utc).isoformat()
    state.last_source_sha256 = source_sha256
    state.processed_partitions.update(part_summary.partition_hashes)
    save_run_state(state_file, state)

    log_event(
        logger,
        "Stage publish complete",
        run_id=run_id,
        status=metrics.status,
        duration_seconds=metrics.duration_seconds,
        alerts=alerts,
    )
    return DagRunResult(
        run_id=run_id,
        mode=mode,
        skipped=False,
        source_sha256=source_sha256,
        rows_in=metrics.rows_in,
        rows_out=metrics.rows_out,
        partitions_written=len(part_summary.written_partitions),
        partitions_skipped=len(part_summary.skipped_partitions),
        alerts=alerts,
        status=metrics.status,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the daily customer funnel DAG")
    parser.add_argument("--events-file", type=Path, help="Path to Retailrocket events.csv")
    parser.add_argument("--mode", choices=("incremental", "backfill"), default="incremental")
    parser.add_argument("--dry-run", action="store_true", help="Check idempotency without writing outputs")
    args = parser.parse_args()

    result = run_daily_dag(events_file=args.events_file, mode=args.mode, dry_run=args.dry_run)
    print(f"DAG run {result.run_id} finished with status={result.status} (skipped={result.skipped})")


if __name__ == "__main__":
    main()
