"""Funnel engine, attribution windows, sessionization, and statistical rigor subpackage."""

from analytics.statistics import (
    STAGE_PRIORITY,
    ProportionTestResult,
    WilsonCI,
    assign_sessions,
    compute_cohort_matrix,
    compute_funnel_sensitivity,
    compute_item_consistent_funnel,
    compute_unattributed_visitors,
    two_proportion_z_test,
    wilson_interval,
)
from scripts.analytics_engine import (
    FUNNEL_STAGES,
    FunnelKPIs,
    compute_chronological_funnel,
    compute_conversion_trends,
    compute_purchase_latency,
    compute_repeat_buyer_summary,
    compute_stage_abandonment,
    extract_funnel_kpis,
)

__all__ = [
    "FUNNEL_STAGES",
    "FunnelKPIs",
    "ProportionTestResult",
    "STAGE_PRIORITY",
    "WilsonCI",
    "assign_sessions",
    "compute_chronological_funnel",
    "compute_cohort_matrix",
    "compute_conversion_trends",
    "compute_funnel_sensitivity",
    "compute_item_consistent_funnel",
    "compute_purchase_latency",
    "compute_repeat_buyer_summary",
    "compute_stage_abandonment",
    "compute_unattributed_visitors",
    "extract_funnel_kpis",
    "two_proportion_z_test",
    "wilson_interval",
]
