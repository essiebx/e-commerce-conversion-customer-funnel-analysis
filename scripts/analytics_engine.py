"""Reusable product analytics functions for e-commerce funnel, trend, latency, and heatmap metrics."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np
import pandas as pd


def compute_repeat_buyer_summary(events: pd.DataFrame) -> pd.DataFrame:
    """Summarize first-time vs. repeat purchasers and order counts from purchase events."""
    columns = [
        "metric",
        "count",
        "share_of_purchasers",
        "notes",
    ]
    if events.empty or "stage" not in events.columns or "user_id" not in events.columns:
        return pd.DataFrame(columns=columns)

    df = events.copy()
    if "event_timestamp" in df.columns:
        df["_ts"] = pd.to_datetime(df["event_timestamp"], utc=True, errors="coerce")
        df = df.sort_values(["user_id", "_ts"], kind="mergesort")

    purchases = df.loc[df["stage"] == "purchase"].copy()
    if purchases.empty:
        return pd.DataFrame(columns=columns)

    user_orders = purchases.groupby("user_id", observed=True).size()
    total_purchasers = int(len(user_orders))
    repeat_buyers = int((user_orders >= 2).sum())
    first_time_only_buyers = int((user_orders == 1).sum())
    total_purchase_events = int(len(purchases))
    repeat_purchase_events = int(max(total_purchase_events - total_purchasers, 0))

    rows = [
        {
            "metric": "First-Time Purchasers (1 order)",
            "count": first_time_only_buyers,
            "share_of_purchasers": round(first_time_only_buyers / total_purchasers, 6) if total_purchasers else 0.0,
            "notes": "Unique buyers with exactly 1 purchase event in dataset",
        },
        {
            "metric": "Repeat Purchasers (2+ orders)",
            "count": repeat_buyers,
            "share_of_purchasers": round(repeat_buyers / total_purchasers, 6) if total_purchasers else 0.0,
            "notes": "Unique buyers with 2 or more chronological purchase events",
        },
        {
            "metric": "Repeat Purchase Events",
            "count": repeat_purchase_events,
            "share_of_purchasers": round(repeat_purchase_events / total_purchase_events, 6) if total_purchase_events else 0.0,
            "notes": "Purchase events beyond each buyer's first transaction",
        },
    ]
    return pd.DataFrame(rows, columns=columns)

FUNNEL_STAGES = ["product_view", "cart", "purchase"]

STAGE_LABELS = {
    "product_view": "Product View",
    "cart": "Add to Cart",
    "purchase": "Transaction",
}

WEEKDAY_ORDER = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]


@dataclass(frozen=True)
class FunnelKPIs:
    unique_visitors: int
    product_viewers: int
    cart_users: int
    purchasers: int
    total_transactions: int
    overall_conversion_rate: float
    add_to_cart_rate: float
    cart_to_purchase_rate: float
    largest_dropoff_stage: str
    largest_dropoff_users: int
    largest_dropoff_rate: float


def compute_chronological_funnel(
    events: pd.DataFrame,
    stages: Iterable[str] = FUNNEL_STAGES,
) -> pd.DataFrame:
    """Compute strict chronological stage-to-stage user progression.

    A user is counted at stage k only if they have an event at stage k whose timestamp
    is greater than or equal to their earliest qualifying timestamp at stage k-1.
    """
    stage_list = list(stages)
    if events.empty or not stage_list:
        return pd.DataFrame(
            columns=[
                "stage",
                "stage_label",
                "users",
                "step_conversion_rate",
                "overall_conversion_rate",
                "drop_off_users",
                "drop_off_rate",
            ]
        )

    df = events.loc[events["stage"].isin(stage_list), ["user_id", "stage", "event_timestamp"]].copy()
    df["event_timestamp"] = pd.to_datetime(df["event_timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["user_id", "event_timestamp"])

    if df.empty:
        return pd.DataFrame(
            columns=[
                "stage",
                "stage_label",
                "users",
                "step_conversion_rate",
                "overall_conversion_rate",
                "drop_off_users",
                "drop_off_rate",
            ]
        )

    first_stage = stage_list[0]
    qualifying_ts = (
        df.loc[df["stage"] == first_stage]
        .groupby("user_id", sort=False)["event_timestamp"]
        .min()
    )

    stage_counts: list[tuple[str, int]] = [(first_stage, int(qualifying_ts.shape[0]))]

    for stage in stage_list[1:]:
        stage_events = df.loc[df["stage"] == stage].merge(
            qualifying_ts.rename("prev_ts"),
            on="user_id",
            how="inner",
        )
        valid_stage = stage_events.loc[stage_events["event_timestamp"] >= stage_events["prev_ts"]]
        qualifying_ts = valid_stage.groupby("user_id", sort=False)["event_timestamp"].min()
        stage_counts.append((stage, int(qualifying_ts.shape[0])))

    rows = []
    top_users = stage_counts[0][1]
    prev_users = top_users

    for idx, (stage, users) in enumerate(stage_counts):
        if idx == 0:
            step_conv = 1.0 if users > 0 else 0.0
            drop_users = 0
            drop_rate = 0.0
        else:
            step_conv = (users / prev_users) if prev_users > 0 else 0.0
            drop_users = max(prev_users - users, 0)
            drop_rate = (drop_users / prev_users) if prev_users > 0 else 0.0

        overall_conv = (users / top_users) if top_users > 0 else 0.0
        rows.append(
            {
                "stage": stage,
                "stage_label": STAGE_LABELS.get(stage, stage),
                "users": users,
                "step_conversion_rate": round(step_conv, 6),
                "overall_conversion_rate": round(overall_conv, 6),
                "drop_off_users": drop_users,
                "drop_off_rate": round(drop_rate, 6),
            }
        )
        prev_users = users

    return pd.DataFrame(rows)


def extract_funnel_kpis(
    funnel_df: pd.DataFrame,
    total_unique_visitors: int | None = None,
    total_transactions: int | None = None,
) -> FunnelKPIs:
    """Derive headline KPI metrics from a chronological funnel table."""
    if funnel_df.empty:
        return FunnelKPIs(0, 0, 0, 0, 0, 0.0, 0.0, 0.0, "Unavailable", 0, 0.0)

    stage_map = funnel_df.set_index("stage")
    viewers = int(stage_map.loc["product_view", "users"]) if "product_view" in stage_map.index else int(funnel_df["users"].iloc[0])
    cart_users = int(stage_map.loc["cart", "users"]) if "cart" in stage_map.index else 0
    purchasers = int(stage_map.loc["purchase", "users"]) if "purchase" in stage_map.index else 0

    visitors = int(total_unique_visitors) if total_unique_visitors is not None else viewers
    tx_count = int(total_transactions) if total_transactions is not None else purchasers

    overall_conv = (purchasers / viewers) if viewers > 0 else 0.0
    atc_rate = (cart_users / viewers) if viewers > 0 else 0.0
    cart_to_purchase = (purchasers / cart_users) if cart_users > 0 else 0.0

    transitions = funnel_df.iloc[1:]
    if not transitions.empty:
        max_row = transitions.loc[transitions["drop_off_users"].idxmax()]
        largest_stage = str(max_row.get("stage_label", max_row["stage"]))
        largest_users = int(max_row["drop_off_users"])
        largest_rate = float(max_row["drop_off_rate"])
    else:
        largest_stage = "Unavailable"
        largest_users = 0
        largest_rate = 0.0

    return FunnelKPIs(
        unique_visitors=visitors,
        product_viewers=viewers,
        cart_users=cart_users,
        purchasers=purchasers,
        total_transactions=tx_count,
        overall_conversion_rate=overall_conv,
        add_to_cart_rate=atc_rate,
        cart_to_purchase_rate=cart_to_purchase,
        largest_dropoff_stage=largest_stage,
        largest_dropoff_users=largest_users,
        largest_dropoff_rate=largest_rate,
    )


def compute_stage_abandonment(funnel_df: pd.DataFrame) -> pd.DataFrame:
    """Build transition-level abandonment table from funnel stage counts."""
    if len(funnel_df) < 2:
        return pd.DataFrame(
            columns=[
                "transition",
                "from_stage",
                "to_stage",
                "entering_users",
                "progressed_users",
                "abandoned_users",
                "abandonment_rate",
                "progression_rate",
                "is_highest_abandonment",
            ]
        )

    rows = []
    for idx in range(1, len(funnel_df)):
        prev_row = funnel_df.iloc[idx - 1]
        curr_row = funnel_df.iloc[idx]
        entering = int(prev_row["users"])
        progressed = int(curr_row["users"])
        abandoned = max(entering - progressed, 0)
        abandon_rate = (abandoned / entering) if entering > 0 else 0.0
        prog_rate = (progressed / entering) if entering > 0 else 0.0

        from_label = str(prev_row.get("stage_label", STAGE_LABELS.get(prev_row["stage"], prev_row["stage"])))
        to_label = str(curr_row.get("stage_label", STAGE_LABELS.get(curr_row["stage"], curr_row["stage"])))

        rows.append(
            {
                "transition": f"{from_label} → {to_label}",
                "from_stage": str(prev_row["stage"]),
                "to_stage": str(curr_row["stage"]),
                "entering_users": entering,
                "progressed_users": progressed,
                "abandoned_users": abandoned,
                "abandonment_rate": round(abandon_rate, 6),
                "progression_rate": round(prog_rate, 6),
            }
        )

    out = pd.DataFrame(rows)
    max_abandon = out["abandoned_users"].max()
    out["is_highest_abandonment"] = out["abandoned_users"] == max_abandon
    return out


def compute_conversion_trends(events: pd.DataFrame, freq: str = "D") -> pd.DataFrame:
    """Compute daily ('D') or weekly ('W') unique-user conversion trends.

    Each period tracks unique visitors performing each stage within that period,
    flagging incomplete boundary periods so trailing partial weeks/days are visible.
    """
    if events.empty:
        return pd.DataFrame(
            columns=[
                "period_start",
                "view_users",
                "cart_users",
                "purchase_users",
                "transactions",
                "overall_conversion_rate",
                "view_to_cart_rate",
                "cart_to_purchase_rate",
                "is_complete_period",
            ]
        )

    df = events.loc[events["stage"].isin(FUNNEL_STAGES), ["user_id", "stage", "event_timestamp"]].copy()
    df["event_timestamp"] = pd.to_datetime(df["event_timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["user_id", "event_timestamp"])

    if freq == "W":
        df["period_start"] = df["event_timestamp"].dt.to_period("W-MON").dt.start_time.dt.tz_localize("UTC")
    else:
        df["period_start"] = df["event_timestamp"].dt.floor("D")

    stage_users = (
        df.groupby(["period_start", "stage"], observed=True)["user_id"]
        .nunique()
        .unstack(fill_value=0)
    )
    for col in FUNNEL_STAGES:
        if col not in stage_users.columns:
            stage_users[col] = 0

    tx_counts = (
        df.loc[df["stage"] == "purchase"]
        .groupby("period_start", observed=True)["user_id"]
        .count()
        .rename("transactions")
    )

    trends = stage_users[FUNNEL_STAGES].join(tx_counts, how="left").fillna({"transactions": 0}).reset_index()
    trends = trends.rename(
        columns={
            "product_view": "view_users",
            "cart": "cart_users",
            "purchase": "purchase_users",
        }
    )
    trends["transactions"] = trends["transactions"].astype(int)
    trends["overall_conversion_rate"] = np.where(
        trends["view_users"] > 0,
        trends["purchase_users"] / trends["view_users"],
        0.0,
    )
    trends["view_to_cart_rate"] = np.where(
        trends["view_users"] > 0,
        trends["cart_users"] / trends["view_users"],
        0.0,
    )
    trends["cart_to_purchase_rate"] = np.where(
        trends["cart_users"] > 0,
        trends["purchase_users"] / trends["cart_users"],
        0.0,
    )

    min_ts = df["event_timestamp"].min()
    max_ts = df["event_timestamp"].max()
    if freq == "W":
        period_end = trends["period_start"] + pd.Timedelta(days=7)
        trends["is_complete_period"] = (trends["period_start"] >= min_ts.floor("D")) & (period_end <= max_ts.ceil("D"))
    else:
        trends["is_complete_period"] = (trends["period_start"] > min_ts.floor("D")) & (
            trends["period_start"] < max_ts.floor("D")
        )

    return trends.sort_values("period_start").reset_index(drop=True)


def compute_purchase_latency(
    events: pd.DataFrame,
    attribution_window_hours: float = 168.0,
) -> pd.DataFrame:
    """Compute chronological user-level transition latency within an attribution window.

    Measures:
    - Product View -> Add to Cart (first qualifying view to first subsequent cart)
    - Add to Cart -> Transaction (first qualifying cart to first subsequent purchase)
    - First Interaction -> Transaction (first view to first qualifying purchase)

    Journeys exceeding `attribution_window_hours` are treated as right-censored
    for the active session window and excluded from bounded latency distributions.
    """
    columns = ["transition", "user_id", "latency_minutes", "latency_hours"]
    if events.empty:
        return pd.DataFrame(columns=columns)

    df = events.loc[events["stage"].isin(FUNNEL_STAGES), ["user_id", "stage", "event_timestamp"]].copy()
    df["event_timestamp"] = pd.to_datetime(df["event_timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["user_id", "event_timestamp"])

    first_view = df.loc[df["stage"] == "product_view"].groupby("user_id")["event_timestamp"].min()

    cart_events = df.loc[df["stage"] == "cart"].merge(first_view.rename("view_ts"), on="user_id", how="inner")
    valid_carts = cart_events.loc[cart_events["event_timestamp"] >= cart_events["view_ts"]]
    first_cart = valid_carts.groupby("user_id").agg(view_ts=("view_ts", "first"), cart_ts=("event_timestamp", "min"))

    purchase_events = df.loc[df["stage"] == "purchase"].merge(first_cart, on="user_id", how="inner")
    valid_purchases = purchase_events.loc[purchase_events["event_timestamp"] >= purchase_events["cart_ts"]]
    first_purchase = valid_purchases.groupby("user_id").agg(
        view_ts=("view_ts", "first"),
        cart_ts=("cart_ts", "first"),
        purchase_ts=("event_timestamp", "min"),
    )

    records: list[pd.DataFrame] = []

    if not first_cart.empty:
        v2c_hours = (first_cart["cart_ts"] - first_cart["view_ts"]).dt.total_seconds() / 3600.0
        v2c_valid = v2c_hours[(v2c_hours >= 0) & (v2c_hours <= attribution_window_hours)]
        records.append(
            pd.DataFrame(
                {
                    "transition": "Product View → Add to Cart",
                    "user_id": v2c_valid.index,
                    "latency_minutes": v2c_valid.values * 60.0,
                    "latency_hours": v2c_valid.values,
                }
            )
        )

    if not first_purchase.empty:
        c2p_hours = (first_purchase["purchase_ts"] - first_purchase["cart_ts"]).dt.total_seconds() / 3600.0
        c2p_valid = c2p_hours[(c2p_hours >= 0) & (c2p_hours <= attribution_window_hours)]
        records.append(
            pd.DataFrame(
                {
                    "transition": "Add to Cart → Transaction",
                    "user_id": c2p_valid.index,
                    "latency_minutes": c2p_valid.values * 60.0,
                    "latency_hours": c2p_valid.values,
                }
            )
        )

        v2p_hours = (first_purchase["purchase_ts"] - first_purchase["view_ts"]).dt.total_seconds() / 3600.0
        v2p_valid = v2p_hours[(v2p_hours >= 0) & (v2p_hours <= attribution_window_hours)]
        records.append(
            pd.DataFrame(
                {
                    "transition": "First Interaction → Transaction",
                    "user_id": v2p_valid.index,
                    "latency_minutes": v2p_valid.values * 60.0,
                    "latency_hours": v2p_valid.values,
                }
            )
        )

    if not records:
        return pd.DataFrame(columns=columns)

    return pd.concat(records, ignore_index=True)


def compute_activity_heatmap(events: pd.DataFrame) -> pd.DataFrame:
    """Compute UTC day-of-week x hour event volume and conversion ratio."""
    if events.empty:
        return pd.DataFrame(
            columns=[
                "day_of_week",
                "hour_utc",
                "total_events",
                "view_events",
                "cart_events",
                "purchase_events",
                "unique_users",
                "purchase_to_view_event_ratio",
            ]
        )

    df = events.loc[events["stage"].isin(FUNNEL_STAGES), ["user_id", "stage", "event_timestamp"]].copy()
    df["event_timestamp"] = pd.to_datetime(df["event_timestamp"], utc=True, errors="coerce")
    df = df.dropna(subset=["event_timestamp"])

    df["day_of_week"] = df["event_timestamp"].dt.day_name()
    df["hour_utc"] = df["event_timestamp"].dt.hour

    stage_counts = (
        df.groupby(["day_of_week", "hour_utc", "stage"], observed=True)["user_id"]
        .count()
        .unstack(fill_value=0)
    )
    for col in FUNNEL_STAGES:
        if col not in stage_counts.columns:
            stage_counts[col] = 0

    unique_users = df.groupby(["day_of_week", "hour_utc"], observed=True)["user_id"].nunique().rename("unique_users")
    heatmap = stage_counts[FUNNEL_STAGES].join(unique_users, how="left").reset_index()
    heatmap = heatmap.rename(
        columns={
            "product_view": "view_events",
            "cart": "cart_events",
            "purchase": "purchase_events",
        }
    )
    heatmap["total_events"] = heatmap["view_events"] + heatmap["cart_events"] + heatmap["purchase_events"]
    heatmap["purchase_to_view_event_ratio"] = np.where(
        heatmap["view_events"] > 0,
        heatmap["purchase_events"] / heatmap["view_events"],
        0.0,
    )
    heatmap["day_of_week"] = pd.Categorical(heatmap["day_of_week"], categories=WEEKDAY_ORDER, ordered=True)
    return heatmap.sort_values(["day_of_week", "hour_utc"]).reset_index(drop=True)


def compute_item_performance(events: pd.DataFrame, top_n: int = 15) -> pd.DataFrame:
    """Rank top items by views if an item identifier column is available in events."""
    item_col = next((col for col in ("item_id", "itemid", "product_id") if col in events.columns), None)
    if events.empty or item_col is None:
        return pd.DataFrame(
            columns=[
                "item_id",
                "product_views",
                "cart_additions",
                "transactions",
                "add_to_cart_rate",
                "purchase_conversion_rate",
            ]
        )

    df = events.loc[events["stage"].isin(FUNNEL_STAGES), [item_col, "user_id", "stage"]].dropna(subset=[item_col]).copy()
    df[item_col] = df[item_col].astype(str)

    grouped = (
        df.groupby([item_col, "stage"], observed=True)["user_id"]
        .nunique()
        .unstack(fill_value=0)
    )
    for col in FUNNEL_STAGES:
        if col not in grouped.columns:
            grouped[col] = 0

    ranked = grouped.sort_values("product_view", ascending=False).head(top_n).reset_index()
    ranked = ranked.rename(
        columns={
            item_col: "item_id",
            "product_view": "product_views",
            "cart": "cart_additions",
            "purchase": "transactions",
        }
    )
    ranked["add_to_cart_rate"] = np.where(
        ranked["product_views"] > 0,
        ranked["cart_additions"] / ranked["product_views"],
        0.0,
    )
    ranked["purchase_conversion_rate"] = np.where(
        ranked["product_views"] > 0,
        ranked["transactions"] / ranked["product_views"],
        0.0,
    )
    return ranked


def build_experiment_opportunities(abandonment_df: pd.DataFrame) -> pd.DataFrame:
    """Translate transition abandonment metrics into quantified experiment scenarios."""
    if abandonment_df.empty:
        return pd.DataFrame(
            columns=[
                "initiative",
                "target_transition",
                "abandoned_users",
                "abandonment_rate",
                "incremental_users_1pct_lift",
                "incremental_users_5pct_rel_lift",
                "impact_score",
                "effort_score",
                "priority_tier",
            ]
        )

    templates = {
        "product_view": [
            ("PDP Social Proof, Stock & Shipping Transparency", 9.2, 4.0, "P1 - Immediate"),
            ("Search Relevance & Personalized Recommendations", 8.5, 6.5, "P1 - High"),
        ],
        "cart": [
            ("Guest Checkout & Streamlined Payment Flow", 7.8, 4.5, "P1 - High"),
            ("Automated Cart Abandonment Recovery Triggers", 7.2, 3.5, "P2 - Quick Win"),
        ],
    }

    rows = []
    for _, row in abandonment_df.iterrows():
        from_stage = str(row["from_stage"])
        abandoned = int(row["abandoned_users"])
        entering = int(row["entering_users"])
        progressed = int(row["progressed_users"])
        abandon_rate = float(row["abandonment_rate"])

        lift_1pp = int(round(entering * 0.01))
        lift_5pct_rel = int(round(progressed * 0.05))

        for initiative, impact, effort, tier in templates.get(
            from_stage,
            [(f"Optimize {row['transition']}", 6.5, 5.0, "P2 - Medium")],
        ):
            rows.append(
                {
                    "initiative": initiative,
                    "target_transition": str(row["transition"]),
                    "abandoned_users": abandoned,
                    "abandonment_rate": round(abandon_rate, 6),
                    "incremental_users_1pct_lift": lift_1pp,
                    "incremental_users_5pct_rel_lift": lift_5pct_rel,
                    "impact_score": impact,
                    "effort_score": effort,
                    "priority_tier": tier,
                }
            )

    return pd.DataFrame(rows)