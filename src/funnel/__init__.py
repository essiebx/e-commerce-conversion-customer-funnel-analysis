"""Canonical ``src/funnel`` namespace package re-exporting pipeline and analytics modules."""

from pipeline.config import PipelineSettings, load_settings
from pipeline.orchestration.dag import DAG_STAGES, run_daily_dag

__all__ = ["DAG_STAGES", "PipelineSettings", "load_settings", "run_daily_dag"]
