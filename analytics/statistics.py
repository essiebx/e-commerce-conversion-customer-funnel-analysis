"""Statistical rigor and multi-definition funnel analysis helpers.

Addresses core methodology critiques:
- Wilson score confidence intervals for conversion rates
- Two-proportion z-test for segment comparisons
- Sensitivity comparison: unbounded vs. 7d / 30d / 30-min session-scoped funnels
- Item-consistent funnel (same item_id across view -> cart -> purchase)
- Direct / unattributed visitors (cart or purchase with no prior product_view)
- Deterministic tie-breaking policy (UTC + stage priority)
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd

STAGE_PRIORITY = {
    "landing": 0,
    "product_view": 1,
    "cart": 2,
    "checkout": 3,
    "purchase": 4,
}


@dataclass(frozen=True)
class WilsonCI:
    """Wilson score confidence interval for a binomial proportion."""

    rate: float
    lower: float
    upper: float
    n: int
    k: int
    z: float = 1.96

    def format_percent(self, decimals: int = 2) -> str:
        return f"{self.rate * 100:.{decimals}f}% [{self.lower * 100:.{decimals}f}%, {self.upper * 100:.{decimals}f}%]"


@dataclass(frozen=True)
class ProportionTestResult:
    """Two-sided two-proportion z-test outcome."""

    rate_a: float
    rate_b: float
    diff: float
    z_stat: float
    p_value: float
    significant_005: bool


def wilson_interval(successes: int, total: int, z: float = 1.96) -> WilsonCI:
    """Compute Wilson score confidence interval for k successes in n trials."""
    if total <= 0:
        return WilsonCI(rate=0.0, lower=0.0, upper=0.0, n=0, k=0, z=z)

    k = max(0, min(int(successes), int(total)))
    n = int(total)
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    half_width = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return WilsonCI(
        rate=p,
        lower=max(0.0, center - half_width),
        upper=min(1.0, center + half_width),
        n=n,
        k=k,
        z=z,
    )


def two_proportion_z_test(k1: int, n1: int, k2: int, n2: int) -> ProportionTestResult:
    """Compute two-sided two-proportion z-test comparing k1/n1 vs. k2/n2."""
    if n1 <= 0 or n2 <= 0:
        return ProportionTestResult(0.0, 0.0, 0.0, 0.0, 1.0, False)

    p1 = k1 / n1
    p2 = k2 / n2
    pooled = (k1 + k2) / (n1 + n2)
    se = math.sqrt(max(pooled * (1.0 - pooled) * (1.0 / n1 + 1.0 / n2), 0.0))
    if se == 0.0:
        return ProportionTestResult(p1, p2, p1 - p2, 0.0, 1.0, False)

    z_stat = (p1 - p2) / se
    p_value = math.erfc(abs(z_stat) / math.sqrt(2.0))
    return ProportionTestResult(
        rate_a=p1,
        rate_b=p2,
        diff=p1 - p2,
        z_stat=z_stat,
        p_value=p_value,
        significant_005=p_value < 0.05,
    )


def _normalize_and_sort_events(events: pd.DataFrame) -> pd.DataFrame:
    """Enforce UTC timestamps and deterministic tie-breaking (stage priority, then row order)."""
    df = events.copy()
    df["event_timestamp"] = pd.to_datetime(df["event_timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["user_id", "stage", "event_timestamp"]).copy()
    df["_stage_priority"] = df["stage"].map(STAGE_PRIORITY).fillna(99).astype(int)
    df["_orig_order"] = np.arange(len(df))
    df = df.sort_values(
        ["user_id", "event_timestamp", "_stage_priority", "_orig_order"],
        kind="mergesort",
    )
    return df


def assign_sessions(events: pd.DataFrame, timeout_minutes: int = 30) -> pd.DataFrame:
    """Assign inactivity-based session IDs per user (default: 30-minute timeout)."""
    df = _normalize_and_sort_events(events)
    if df.empty:
        df["derived_session_id"] = pd.Series(dtype=str)
        return df

    gap = df.groupby("user_id", observed=True)["event_timestamp"].diff()
    new_session = gap.isna() | (gap > pd.Timedelta(minutes=timeout_minutes))
    session_num = new_session.groupby(df["user_id"], observed=True).cumsum()
    df["derived_session_id"] = df["user_id"].astype(str) + "::S" + session_num.astype(str)
    return df


def compute_unattributed_visitors(events: pd.DataFrame) -> dict[str, int]:
    """Quantify visitors who cart or purchase without any prior product_view."""
    df = _normalize_and_sort_events(events)
    if df.empty:
        return {
            "total_unique_visitors": 0,
            "view_visitors": 0,
            "direct_cart_no_view_visitors": 0,
            "direct_purchase_no_view_visitors": 0,
            "unattributed_visitors": 0,
        }

    all_visitors = set(df["user_id"].unique())
    view_visitors = set(df.loc[df["stage"] == "product_view", "user_id"].unique())
    cart_visitors = set(df.loc[df["stage"] == "cart", "user_id"].unique())
    purchase_visitors = set(df.loc[df["stage"] == "purchase", "user_id"].unique())

    no_view = all_visitors - view_visitors
    return {
        "total_unique_visitors": len(all_visitors),
        "view_visitors": len(view_visitors),
        "direct_cart_no_view_visitors": len(cart_visitors & no_view),
        "direct_purchase_no_view_visitors": len(purchase_visitors & no_view),
        "unattributed_visitors": len(no_view),
    }


def _count_windowed_funnel(
    df: pd.DataFrame,
    *,
    key_cols: list[str],
    window_hours: float | None = None,
) -> tuple[int, int, int]:
    """Count (view, cart, purchase) keys with chronological order and optional window."""
    if df.empty:
        return 0, 0, 0

    views = (
        df.loc[df["stage"] == "product_view", key_cols + ["event_timestamp"]]
        .groupby(key_cols, observed=True)["event_timestamp"]
        .min()
        .rename("view_ts")
    )
    n_view = int(len(views))
    if n_view == 0:
        return 0, 0, 0

    carts_raw = df.loc[df["stage"] == "cart", key_cols + ["event_timestamp"]].merge(
        views.reset_index(),
        on=key_cols,
        how="inner",
    )
    cart_mask = carts_raw["event_timestamp"] >= carts_raw["view_ts"]
    if window_hours is not None:
        cart_mask &= (carts_raw["event_timestamp"] - carts_raw["view_ts"]) <= pd.Timedelta(hours=window_hours)

    carts = (
        carts_raw.loc[cart_mask]
        .groupby(key_cols, observed=True)["event_timestamp"]
        .min()
        .rename("cart_ts")
    )
    n_cart = int(len(carts))
    if n_cart == 0:
        return n_view, 0, 0

    purchases_raw = df.loc[df["stage"] == "purchase", key_cols + ["event_timestamp"]].merge(
        carts.reset_index(),
        on=key_cols,
        how="inner",
    )
    purch_mask = purchases_raw["event_timestamp"] >= purchases_raw["cart_ts"]
    if window_hours is not None:
        purch_mask &= (purchases_raw["event_timestamp"] - purchases_raw["cart_ts"]) <= pd.Timedelta(hours=window_hours)

    purchases = purchases_raw.loc[purch_mask].groupby(key_cols, observed=True)["event_timestamp"].min()
    return n_view, n_cart, int(len(purchases))


def compute_funnel_sensitivity(
    events: pd.DataFrame,
    *,
    windows_hours: Iterable[float | None] = (None, 168.0, 720.0),
    session_timeout_minutes: int = 30,
) -> pd.DataFrame:
    """Compare unbounded, time-windowed (e.g. 7d/30d), and session-scoped funnels."""
    df = _normalize_and_sort_events(events)
    rows = []

    for window in windows_hours:
        label = "unbounded" if window is None else f"{int(window // 24)}d_window"
        n_view, n_cart, n_purch = _count_windowed_funnel(df, key_cols=["user_id"], window_hours=window)
        v2c = wilson_interval(n_cart, n_view)
        c2p = wilson_interval(n_purch, n_cart)
        ov = wilson_interval(n_purch, n_view)
        rows.append(
            {
                "definition": label,
                "view_entities": n_view,
                "cart_entities": n_cart,
                "purchase_entities": n_purch,
                "view_to_cart_rate": round(v2c.rate, 6),
                "view_to_cart_ci_low": round(v2c.lower, 6),
                "view_to_cart_ci_high": round(v2c.upper, 6),
                "cart_to_purchase_rate": round(c2p.rate, 6),
                "overall_conversion_rate": round(ov.rate, 6),
                "overall_ci_low": round(ov.lower, 6),
                "overall_ci_high": round(ov.upper, 6),
            }
        )

    sessionized = assign_sessions(df, timeout_minutes=session_timeout_minutes)
    n_view, n_cart, n_purch = _count_windowed_funnel(
        sessionized,
        key_cols=["derived_session_id"],
        window_hours=None,
    )
    v2c = wilson_interval(n_cart, n_view)
    c2p = wilson_interval(n_purch, n_cart)
    ov = wilson_interval(n_purch, n_view)
    rows.append(
        {
            "definition": f"session_{session_timeout_minutes}m",
            "view_entities": n_view,
            "cart_entities": n_cart,
            "purchase_entities": n_purch,
            "view_to_cart_rate": round(v2c.rate, 6),
            "view_to_cart_ci_low": round(v2c.lower, 6),
            "view_to_cart_ci_high": round(v2c.upper, 6),
            "cart_to_purchase_rate": round(c2p.rate, 6),
            "overall_conversion_rate": round(ov.rate, 6),
            "overall_ci_low": round(ov.lower, 6),
            "overall_ci_high": round(ov.upper, 6),
        }
    )

    return pd.DataFrame(rows)


def compute_item_consistent_funnel(
    events: pd.DataFrame,
    *,
    window_hours: float | None = 168.0,
) -> dict[str, object]:
    """Compare user-level (cross-item allowed) vs. item-consistent funnel progression."""
    if "item_id" not in events.columns:
        raise ValueError("item_id column is required for item-consistent funnel analysis")

    df = _normalize_and_sort_events(events).dropna(subset=["item_id"])
    u_view, u_cart, u_purch = _count_windowed_funnel(df, key_cols=["user_id"], window_hours=window_hours)
    i_view, i_cart, i_purch = _count_windowed_funnel(df, key_cols=["user_id", "item_id"], window_hours=window_hours)

    u_rate = (u_purch / u_view) if u_view else 0.0
    i_rate = (i_purch / i_view) if i_view else 0.0

    return {
        "user_level": {"view": u_view, "cart": u_cart, "purchase": u_purch, "overall_rate": round(u_rate, 6)},
        "item_consistent": {"view": i_view, "cart": i_cart, "purchase": i_purch, "overall_rate": round(i_rate, 6)},
        "cross_item_purchase_delta": max(u_purch - i_purch, 0),
        "conversion_rate_delta": round(u_rate - i_rate, 6),
    }


def compute_cohort_matrix(events: pd.DataFrame, freq: str = "M") -> pd.DataFrame:
    """Compute view-to-purchase acquisition cohort conversion summary."""
    df = _normalize_and_sort_events(events)
    if df.empty:
        return pd.DataFrame(columns=["cohort_period", "acquired_viewers", "purchasers", "conversion_rate"])

    first_view = (
        df.loc[df["stage"] == "product_view"]
        .groupby("user_id", observed=True)["event_timestamp"]
        .min()
    )
    if first_view.empty:
        return pd.DataFrame(columns=["cohort_period", "acquired_viewers", "purchasers", "conversion_rate"])

    purchasers = set(df.loc[df["stage"] == "purchase", "user_id"].unique())
    cohort_df = pd.DataFrame(
        {
            "user_id": first_view.index,
            "cohort_period": first_view.dt.tz_convert(None).dt.to_period(freq).astype(str).to_numpy(),
            "purchased": first_view.index.isin(purchasers),
        }
    )
    summary = (
        cohort_df.groupby("cohort_period", sort=True)
        .agg(acquired_viewers=("user_id", "nunique"), purchasers=("purchased", "sum"))
        .reset_index()
    )
    summary["purchasers"] = summary["purchasers"].astype(int)
    summary["conversion_rate"] = np.where(
        summary["acquired_viewers"] > 0,
        summary["purchasers"] / summary["acquired_viewers"],
        0.0,
    )
    return summary
