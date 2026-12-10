"""Generate funnel, abandonment, trend, latency, heatmap, and opportunity reports."""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.analytics_engine import (
    FUNNEL_STAGES,
    build_experiment_opportunities,
    compute_activity_heatmap,
    compute_chronological_funnel,
    compute_conversion_trends,
    compute_item_performance,
    compute_purchase_latency,
    compute_repeat_buyer_summary,
    compute_stage_abandonment,
)

CLEAN_DATA_PATH = ROOT / "data" / "processed" / "ecommerce_funnel_events_clean.csv"
QUALITY_SOURCE_PATH = ROOT / "data" / "processed" / "data_quality_summary.csv"
REPORTS_DIR = ROOT / "reports"


def summarize_latency_distribution(latency_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate latency percentiles and binned counts so cloud deployment stays lightweight."""
    if latency_df.empty:
        return pd.DataFrame(
            columns=[
                "transition",
                "sample_users",
                "median_minutes",
                "p25_minutes",
                "p75_minutes",
                "p90_minutes",
                "bucket_label",
                "bucket_order",
                "user_count",
                "share_of_users",
            ]
        )

    bins = [-0.001, 1 / 60, 5 / 60, 15 / 60, 1.0, 6.0, 24.0, 72.0, 168.0]
    labels = [
        "< 1 min",
        "1-5 min",
        "5-15 min",
        "15-60 min",
        "1-6 hrs",
        "6-24 hrs",
        "1-3 days",
        "3-7 days",
    ]

    rows = []
    for transition, group in latency_df.groupby("transition", sort=False):
        mins = group["latency_minutes"]
        p25, med, p75, p90 = mins.quantile([0.25, 0.50, 0.75, 0.90]).tolist()
        total_users = int(len(group))

        binned = pd.cut(group["latency_hours"], bins=bins, labels=labels)
        counts = binned.value_counts().reindex(labels, fill_value=0)

        for idx, (bucket_label, count) in enumerate(counts.items()):
            rows.append(
                {
                    "transition": transition,
                    "sample_users": total_users,
                    "median_minutes": round(float(med), 2),
                    "p25_minutes": round(float(p25), 2),
                    "p75_minutes": round(float(p75), 2),
                    "p90_minutes": round(float(p90), 2),
                    "bucket_label": str(bucket_label),
                    "bucket_order": idx,
                    "user_count": int(count),
                    "share_of_users": round(float(count) / total_users, 6) if total_users > 0 else 0.0,
                }
            )

    return pd.DataFrame(rows)


def compute_segments(events: pd.DataFrame) -> pd.DataFrame:
    """Aggregate unique users and normalized value indicators by available dimensions."""
    dims = [c for c in ("campaign", "channel", "device", "stage") if c in events.columns]
    if not dims:
        return pd.DataFrame()

    df = events.loc[events["stage"].isin(FUNNEL_STAGES)].copy()
    for col in ("cart_value", "revenue"):
        if col not in df.columns:
            df[col] = 0.0

    seg = (
        df.groupby(dims, observed=True)
        .agg(
            users=("user_id", "nunique"),
            events=("event_id", "count") if "event_id" in df.columns else ("user_id", "count"),
            normalized_cart_indicator=("cart_value", "sum"),
            normalized_purchase_indicator=("revenue", "sum"),
        )
        .reset_index()
    )
    return seg


def compute_legacy_opportunity(abandonment_df: pd.DataFrame) -> pd.DataFrame:
    """Preserve backward-compatible revenue_opportunity.csv schema for tests and CI."""
    if abandonment_df.empty:
        return pd.DataFrame(
            columns=[
                "from_stage",
                "to_stage",
                "abandoned_users",
                "abandonment_rate",
                "estimated_avg_purchase",
                "estimated_recovery_opportunity",
            ]
        )

    out = abandonment_df[["from_stage", "to_stage", "abandoned_users", "abandonment_rate"]].copy()
    out["estimated_avg_purchase"] = 1.0
    out["estimated_recovery_opportunity"] = (out["abandoned_users"] * 0.05).round(2)
    return out


def save_funnel_chart(funnel_df: pd.DataFrame, output_path: Path) -> None:
    """Export static funnel conversion summary chart."""
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    colors = ["#14263D", "#2563EB", "#14B8A6"][: len(funnel_df)]
    bars = ax.bar(funnel_df["stage_label"], funnel_df["users"], color=colors, width=0.55)
    ax.set_title("Chronological E-Commerce Funnel Progression", fontsize=12, fontweight="bold", color="#14263D")
    ax.set_ylabel("Unique Users", color="#64748B")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(axis="y", linestyle="--", alpha=0.35, color="#CBD5E1")

    for bar, (_, row) in zip(bars, funnel_df.iterrows()):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height(),
            f"{int(row['users']):,}\n({row['overall_conversion_rate']:.2%})",
            ha="center",
            va="bottom",
            fontsize=9,
            color="#14263D",
        )

    plt.tight_layout()
    fig.savefig(output_path)
    plt.close(fig)


def run_analysis(clean_data_path: Path = CLEAN_DATA_PATH, reports_dir: Path = REPORTS_DIR) -> None:
    reports_dir.mkdir(parents=True, exist_ok=True)

    if not clean_data_path.exists():
        raise FileNotFoundError(f"Cleaned dataset not found at {clean_data_path}")

    events = pd.read_csv(clean_data_path)
    events = events.loc[events["stage"].isin(FUNNEL_STAGES)].copy()

    funnel_df = compute_chronological_funnel(events)
    abandonment_df = compute_stage_abandonment(funnel_df)
    segment_df = compute_segments(events)
    opportunity_df = compute_legacy_opportunity(abandonment_df)
    daily_trends_df = compute_conversion_trends(events, freq="D")
    weekly_trends_df = compute_conversion_trends(events, freq="W")
    latency_raw = compute_purchase_latency(events, attribution_window_hours=168.0)
    latency_summary_df = summarize_latency_distribution(latency_raw)
    heatmap_df = compute_activity_heatmap(events)
    item_perf_df = compute_item_performance(events, top_n=15)
    repeat_buyer_df = compute_repeat_buyer_summary(events)
    experiment_df = build_experiment_opportunities(abandonment_df)

    funnel_df.to_csv(reports_dir / "funnel_summary.csv", index=False)
    abandonment_df.to_csv(reports_dir / "stage_abandonment.csv", index=False)
    segment_df.to_csv(reports_dir / "segment_summary.csv", index=False)
    opportunity_df.to_csv(reports_dir / "revenue_opportunity.csv", index=False)
    daily_trends_df.to_csv(reports_dir / "daily_trends.csv", index=False)
    weekly_trends_df.to_csv(reports_dir / "weekly_trends.csv", index=False)
    latency_summary_df.to_csv(reports_dir / "purchase_latency_summary.csv", index=False)
    heatmap_df.to_csv(reports_dir / "activity_heatmap.csv", index=False)
    item_perf_df.to_csv(reports_dir / "item_performance.csv", index=False)
    repeat_buyer_df.to_csv(reports_dir / "repeat_buyer_summary.csv", index=False)
    experiment_df.to_csv(reports_dir / "experiment_opportunities.csv", index=False)

    save_funnel_chart(funnel_df, reports_dir / "funnel_conversion.png")

    if QUALITY_SOURCE_PATH.exists():
        shutil.copy2(QUALITY_SOURCE_PATH, reports_dir / "data_quality_summary.csv")

    ts = pd.to_datetime(events["event_timestamp"], utc=True, errors="coerce").dropna()
    tx_count = int((events["stage"] == "purchase").sum())
    manifest = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_dataset": str(clean_data_path.relative_to(ROOT)) if clean_data_path.is_relative_to(ROOT) else str(clean_data_path),
        "total_events": int(len(events)),
        "unique_visitors": int(events["user_id"].nunique()),
        "total_transactions": tx_count,
        "date_range_start_utc": ts.min().isoformat() if not ts.empty else None,
        "date_range_end_utc": ts.max().isoformat() if not ts.empty else None,
        "attribution_window_hours": 168,
        "limitations": [
            "Device, marketing channel, and campaign attributes are unavailable in Retailrocket logs (recorded as unknown).",
            "Landing page and mid-checkout form events are not logged.",
            "Cart and revenue values are unit count indicators (1.00), not monetary currency values.",
        ],
    }
    (reports_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run_analysis()