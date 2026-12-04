"""Windowed cohort metrics derived from chronological funnel events.

A visitor enters the cohort on the UTC day of their first product view.
Cart credit requires that first view to be at or before the first cart.
Purchase credit requires a first view and a first cart at or before the
first purchase. That is the same rule as ``scripts.analyze_funnel.funnel_summary``.
Repeat events keep the earliest timestamp. Purchase rows are counted
separately from unique purchasers.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

WINDOWS: dict[str, pd.Timedelta | None] = {
    "1d": pd.Timedelta(days=1),
    "7d": pd.Timedelta(days=7),
    "30d": pd.Timedelta(days=30),
    "unbounded": None,
}

COUNT_COLUMNS = ["viewers", "carters", "purchasers", "transaction_events"]
WEEKDAY_ORDER = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
PATH_LABELS = {
    "view_cart_purchase": "Viewed, cart, and purchased",
    "view_cart": "Viewed and added to cart",
    "view_only": "Viewed only",
    "view_purchase_without_cart": "Purchased without a chronological cart",
    "cart_without_view": "Cart without a product view",
    "purchase_without_view": "Purchase without a product view",
    "other": "Other",
}
LATENCY_METRICS = ("view_to_cart", "cart_to_purchase", "view_to_purchase")
LATENCY_LABELS = {
    "view_to_cart": "View to cart",
    "cart_to_purchase": "Cart to purchase",
    "view_to_purchase": "View to purchase",
}


def prepare_events(frame: pd.DataFrame) -> pd.DataFrame:
    required = {"user_id", "stage", "event_timestamp"}
    missing = required - set(frame.columns)
    if missing:
        raise ValueError(f"Missing required columns: {sorted(missing)}")
    events = frame.loc[:, ["user_id", "stage", "event_timestamp"]].copy()
    events["user_id"] = events["user_id"].astype(str)
    events["stage"] = events["stage"].astype(str)
    events["event_timestamp"] = pd.to_datetime(events["event_timestamp"], utc=True, errors="coerce")
    events = events.dropna(subset=["user_id", "stage", "event_timestamp"])
    events = events.loc[events["user_id"].str.len() > 0]
    return events.reset_index(drop=True)


def user_stage_times(events: pd.DataFrame) -> pd.DataFrame:
    """Earliest timestamp of each funnel stage for each visitor."""
    if events.empty:
        return pd.DataFrame(columns=["first_view", "first_cart", "first_purchase"])
    times = (
        events.groupby(["user_id", "stage"], sort=False)["event_timestamp"]
        .min()
        .unstack("stage")
    )
    renamed = pd.DataFrame(index=times.index)
    renamed["first_view"] = times["product_view"] if "product_view" in times.columns else pd.NaT
    renamed["first_cart"] = times["cart"] if "cart" in times.columns else pd.NaT
    renamed["first_purchase"] = times["purchase"] if "purchase" in times.columns else pd.NaT
    for column in renamed.columns:
        renamed[column] = pd.to_datetime(renamed[column], utc=True, errors="coerce")
    return renamed


def _cart_mask(users: pd.DataFrame, window: pd.Timedelta | None) -> pd.Series:
    eligible = (
        users["first_view"].notna()
        & users["first_cart"].notna()
        & (users["first_view"] <= users["first_cart"])
    )
    if window is not None:
        eligible &= (users["first_cart"] - users["first_view"]) <= window
    return eligible


def _purchase_mask(users: pd.DataFrame, window: pd.Timedelta | None) -> pd.Series:
    eligible = (
        users["first_view"].notna()
        & users["first_cart"].notna()
        & users["first_purchase"].notna()
        & (users["first_view"] <= users["first_purchase"])
        & (users["first_cart"] <= users["first_purchase"])
    )
    if window is not None:
        eligible &= (users["first_purchase"] - users["first_view"]) <= window
    return eligible


def _cohort_dates(users: pd.DataFrame) -> pd.Series:
    viewed = users["first_view"].dt.tz_convert("UTC").dt.floor("D")
    return viewed


def conversion_rates(viewers: int, carters: int, purchasers: int) -> dict[str, float | None]:
    def rate(numerator: int, denominator: int) -> float | None:
        if denominator <= 0:
            return None
        return numerator / denominator

    return {
        "add_to_cart_rate": rate(carters, viewers),
        "cart_to_purchase_rate": rate(purchasers, carters),
        "visitor_to_purchase_rate": rate(purchasers, viewers),
    }


def _empty_cohort() -> pd.DataFrame:
    return pd.DataFrame(columns=["window", "cohort_date", *COUNT_COLUMNS])


def _transaction_counts(
    events: pd.DataFrame,
    users: pd.DataFrame,
    window: pd.Timedelta | None,
) -> pd.Series:
    purchases = events.loc[events["stage"] == "purchase", ["user_id", "event_timestamp"]]
    viewers = users.loc[users["first_view"].notna(), ["first_view"]]
    if purchases.empty or viewers.empty:
        return pd.Series(dtype="int64")
    merged = purchases.merge(viewers, left_on="user_id", right_index=True, how="inner")
    eligible = merged["event_timestamp"] >= merged["first_view"]
    if window is not None:
        eligible &= merged["event_timestamp"] <= (merged["first_view"] + window)
    merged = merged.loc[eligible]
    if merged.empty:
        return pd.Series(dtype="int64")
    cohort_date = merged["first_view"].dt.tz_convert("UTC").dt.floor("D").dt.strftime("%Y-%m-%d")
    return merged.groupby(cohort_date, sort=False).size().astype("int64")


def cohort_daily(events: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    """Daily cohort counts for every attribution window."""
    if users.empty or users["first_view"].isna().all():
        return _empty_cohort()

    cohort_date = _cohort_dates(users).dt.strftime("%Y-%m-%d")
    rows = []
    for name, window in WINDOWS.items():
        cart = _cart_mask(users, window)
        purchase = _purchase_mask(users, window)
        viewers = users["first_view"].notna()
        frame = pd.DataFrame({
            "cohort_date": cohort_date.loc[viewers],
            "viewers": 1,
            "carters": cart.loc[viewers].astype("int64"),
            "purchasers": purchase.loc[viewers].astype("int64"),
        })
        counts = frame.groupby("cohort_date", sort=True)[["viewers", "carters", "purchasers"]].sum()
        transactions = _transaction_counts(events, users, window)
        counts["transaction_events"] = transactions.reindex(counts.index).fillna(0).astype("int64")
        counts = counts.reset_index()
        counts.insert(0, "window", name)
        rows.append(counts)
    result = pd.concat(rows, ignore_index=True)
    for column in COUNT_COLUMNS:
        result[column] = result[column].astype("int64")
    return result


def _format_hours(hours: float) -> str:
    if hours < 1:
        return f"{hours * 60:.0f}m"
    if hours < 48:
        return f"{hours:.1f}h"
    return f"{hours / 24:.1f}d"


def _duration_edges(hours: np.ndarray) -> tuple[np.ndarray, float]:
    finite = hours[np.isfinite(hours)]
    if finite.size == 0:
        return np.array([0.0, 1.0]), 1.0
    p99 = float(np.quantile(finite, 0.99))
    if p99 <= 0:
        return np.array([0.0, 0.0]), 0.0
    positive = finite[finite > 0]
    floor = float(positive.min()) if positive.size else p99
    if floor >= p99:
        return np.array([0.0, p99], dtype=float), p99
    inner = np.logspace(np.log10(max(floor, 1e-6)), np.log10(p99), num=8)
    edges = np.unique(np.concatenate([np.array([0.0]), inner, np.array([p99])]))
    return edges.astype(float), p99


def _hours_between(later: pd.Series, earlier: pd.Series) -> np.ndarray:
    return ((later - earlier).dt.total_seconds() / 3600.0).to_numpy(dtype=float)


def _bin_records(
    window: str,
    metric: str,
    cohort_dates: pd.Series,
    hours: np.ndarray,
) -> list[dict]:
    if hours.size == 0:
        return []
    edges, p99 = _duration_edges(hours)
    if p99 <= 0:
        labels = [("0", 0.0, 0.0, 0)]
        indexes = np.zeros(hours.shape, dtype=int)
        overflow_index = None
    else:
        indexes = np.digitize(hours, edges, right=False) - 1
        indexes = np.clip(indexes, 0, len(edges) - 1)
        overflow_index = len(edges) - 1
        labels = []
        for position in range(len(edges) - 1):
            labels.append((
                f"{_format_hours(edges[position])}–{_format_hours(edges[position + 1])}",
                float(edges[position]),
                float(edges[position + 1]),
                0,
            ))
        labels.append((f">{_format_hours(edges[-1])}", float(edges[-1]), np.inf, 1))

    frame = pd.DataFrame({
        "cohort_date": cohort_dates.to_numpy(),
        "bin_index": indexes,
    })
    counts = frame.groupby(["cohort_date", "bin_index"], sort=False).size()
    records = []
    for (cohort_date, bin_index), users in counts.items():
        label, left, right, overflow = labels[int(bin_index)]
        records.append({
            "window": window,
            "cohort_date": cohort_date,
            "metric": metric,
            "bin_order": int(bin_index),
            "bin_label": label,
            "bin_left_hours": left,
            "bin_right_hours": None if overflow_index is not None and int(bin_index) == overflow_index else right,
            "users": int(users),
            "is_overflow": int(overflow),
        })
    return records


def latency_bins(users: pd.DataFrame) -> pd.DataFrame:
    """Histogram bins for visitors who reached the later stage inside the window.

    Visitors who never reach that stage are right-censored and are omitted.
    Bin edges are the global 99th percentile for the metric and window, plus
    an overflow bin.
    """
    columns = [
        "window", "cohort_date", "metric", "bin_order", "bin_label",
        "bin_left_hours", "bin_right_hours", "users", "is_overflow",
    ]
    if users.empty:
        return pd.DataFrame(columns=columns)

    cohort_date = _cohort_dates(users).dt.strftime("%Y-%m-%d")
    records: list[dict] = []
    for name, window in WINDOWS.items():
        cart = _cart_mask(users, window)
        purchase = _purchase_mask(users, window)
        populations = {
            "view_to_cart": cart,
            "cart_to_purchase": purchase & cart,
            "view_to_purchase": purchase,
        }
        spans = {
            "view_to_cart": ("first_cart", "first_view"),
            "cart_to_purchase": ("first_purchase", "first_cart"),
            "view_to_purchase": ("first_purchase", "first_view"),
        }
        for metric, mask in populations.items():
            if not mask.any():
                continue
            later, earlier = spans[metric]
            hours = _hours_between(users.loc[mask, later], users.loc[mask, earlier])
            records.extend(_bin_records(name, metric, cohort_date.loc[mask], hours))
    if not records:
        return pd.DataFrame(columns=columns)
    result = pd.DataFrame.from_records(records, columns=columns)
    result["users"] = result["users"].astype("int64")
    result["bin_order"] = result["bin_order"].astype("int64")
    return result.sort_values(["window", "metric", "cohort_date", "bin_order"]).reset_index(drop=True)


def _monday(timestamps: pd.Series) -> pd.Series:
    utc = timestamps.dt.tz_convert("UTC").dt.floor("D")
    return utc - pd.to_timedelta(utc.dt.dayofweek, unit="D")


def retention_weekly(events: pd.DataFrame, users: pd.DataFrame) -> pd.DataFrame:
    """Weekly return of product viewers, anchored on the Monday of the first view.

    ``users_active`` counts viewers with any event in that week. ``purchasers``
    counts viewers whose chronological purchase timestamp falls in that week.
    A week is fully observed only when the dataset extends through its Sunday.
    """
    columns = [
        "cohort_week", "week_index", "cohort_size", "users_active",
        "purchasers", "fully_observed",
    ]
    viewers = users.loc[users["first_view"].notna()].copy()
    if viewers.empty or events.empty:
        return pd.DataFrame(columns=columns)

    viewers["cohort_week"] = _monday(viewers["first_view"])
    purchase = _purchase_mask(users, None)
    viewers["purchase_time"] = users["first_purchase"].where(purchase.reindex(viewers.index).fillna(False))
    cohort_size = viewers.groupby("cohort_week").size()
    max_ts = events["event_timestamp"].max()

    activity = events.loc[events["user_id"].isin(viewers.index), ["user_id", "event_timestamp"]].copy()
    activity["week"] = _monday(activity["event_timestamp"])
    activity = activity.drop_duplicates(["user_id", "week"])
    activity = activity.merge(
        viewers[["cohort_week"]],
        left_on="user_id",
        right_index=True,
        how="inner",
    )
    activity["week_index"] = ((activity["week"] - activity["cohort_week"]).dt.days // 7).astype("int64")
    activity = activity.loc[activity["week_index"] >= 0]
    active_counts = (
        activity.groupby(["cohort_week", "week_index"])["user_id"]
        .nunique()
        .rename("users_active")
    )

    purchased = viewers.loc[viewers["purchase_time"].notna(), ["cohort_week", "purchase_time"]].copy()
    if purchased.empty:
        purchase_counts = pd.Series(dtype="int64", name="purchasers")
    else:
        purchased["week"] = _monday(purchased["purchase_time"])
        purchased["week_index"] = ((purchased["week"] - purchased["cohort_week"]).dt.days // 7).astype("int64")
        purchased = purchased.loc[purchased["week_index"] >= 0]
        purchase_counts = (
            purchased.groupby(["cohort_week", "week_index"])
            .size()
            .rename("purchasers")
        )

    max_index = int(active_counts.index.get_level_values("week_index").max()) if len(active_counts) else 0
    index = pd.MultiIndex.from_product(
        [cohort_size.index, range(max_index + 1)],
        names=["cohort_week", "week_index"],
    )
    result = pd.DataFrame(index=index)
    result["cohort_size"] = result.index.get_level_values("cohort_week").map(cohort_size).astype("int64")
    result["users_active"] = active_counts.reindex(index).fillna(0).astype("int64")
    result["purchasers"] = purchase_counts.reindex(index).fillna(0).astype("int64")
    result = result.reset_index()
    week_start = pd.to_datetime(result["cohort_week"], utc=True)
    week_end = week_start + pd.to_timedelta(result["week_index"] * 7 + 6, unit="D") + pd.Timedelta(hours=23, minutes=59, seconds=59)
    result["fully_observed"] = (week_end <= max_ts).astype("int64")
    result["cohort_week"] = week_start.dt.strftime("%Y-%m-%d")
    return result[columns].sort_values(["cohort_week", "week_index"]).reset_index(drop=True)


def _attach_rates(grouped: pd.DataFrame) -> pd.DataFrame:
    rates = [
        conversion_rates(int(viewers), int(carters), int(purchasers))
        for viewers, carters, purchasers in zip(grouped["viewers"], grouped["carters"], grouped["purchasers"])
    ]
    return pd.concat([grouped.reset_index(drop=True), pd.DataFrame(rates)], axis=1)


def funnel_table(viewers: int, carters: int, purchasers: int) -> pd.DataFrame:
    """Stage metrics with one denominator rule: each step divides by the prior stage."""
    stages = [("Product view", viewers), ("Add to cart", carters), ("Transaction", purchasers)]
    rows = []
    for index, (stage, users) in enumerate(stages):
        previous = stages[index - 1][1] if index else users
        lost = 0 if index == 0 else previous - users
        rows.append({
            "stage": stage,
            "users": int(users),
            "step_conversion_rate": None if previous <= 0 else users / previous,
            "abandonment_rate": None if index == 0 or previous <= 0 else lost / previous,
            "users_lost": int(lost),
            "overall_conversion_rate": None if viewers <= 0 else users / viewers,
        })
    return pd.DataFrame(rows)


def event_bounds(frame: pd.DataFrame) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    events = prepare_events(frame)
    if events.empty:
        return None, None
    return events["event_timestamp"].min(), events["event_timestamp"].max()


def activity_hourly(events: pd.DataFrame) -> pd.DataFrame:
    """Event counts by UTC date, hour, and stage. Counts are additive."""
    columns = ["event_date", "hour", "stage", "events"]
    if events.empty:
        return pd.DataFrame(columns=columns)
    frame = pd.DataFrame({
        "event_date": events["event_timestamp"].dt.tz_convert("UTC").dt.strftime("%Y-%m-%d"),
        "hour": events["event_timestamp"].dt.tz_convert("UTC").dt.hour.astype("int64"),
        "stage": events["stage"],
    })
    counts = frame.groupby(["event_date", "hour", "stage"], sort=True).size().rename("events").reset_index()
    counts["events"] = counts["events"].astype("int64")
    return counts


def _classify_paths(users: pd.DataFrame, window: pd.Timedelta | None) -> pd.Series:
    has_view = users["first_view"].notna()
    has_cart = users["first_cart"].notna()
    has_purchase = users["first_purchase"].notna()
    cart = _cart_mask(users, window)
    purchase = _purchase_mask(users, window)
    path = pd.Series("other", index=users.index, dtype="object")
    path.loc[has_view & purchase] = "view_cart_purchase"
    path.loc[has_view & ~purchase & cart] = "view_cart"
    path.loc[has_view & ~purchase & ~cart & has_purchase] = "view_purchase_without_cart"
    path.loc[has_view & ~purchase & ~cart & ~has_purchase] = "view_only"
    path.loc[~has_view & has_cart] = "cart_without_view"
    path.loc[~has_view & ~has_cart & has_purchase] = "purchase_without_view"
    return path


def journey_paths(users: pd.DataFrame) -> pd.DataFrame:
    """Mutually exclusive journey outcomes by cohort entry date and window."""
    columns = ["window", "cohort_date", "path", "users"]
    if users.empty:
        return pd.DataFrame(columns=columns)
    cohort_date = _cohort_dates(users).dt.strftime("%Y-%m-%d").fillna("")
    rows = []
    for name, window in WINDOWS.items():
        frame = pd.DataFrame({
            "cohort_date": cohort_date,
            "path": _classify_paths(users, window),
        })
        counts = frame.groupby(["cohort_date", "path"], sort=True).size().rename("users").reset_index()
        counts.insert(0, "window", name)
        rows.append(counts)
    result = pd.concat(rows, ignore_index=True)
    result["users"] = result["users"].astype("int64")
    return result


def build_dashboard_extracts(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    events = prepare_events(frame)
    users = user_stage_times(events)
    return {
        "cohort_daily": cohort_daily(events, users),
        "latency_bins": latency_bins(users),
        "retention_weekly": retention_weekly(events, users),
        "activity_hourly": activity_hourly(events),
        "journey_paths": journey_paths(users),
    }


def reconcile_with_funnel(summary: pd.DataFrame, cohort_daily_frame: pd.DataFrame) -> None:
    """Unbounded cohort sums must match chronological ``funnel_summary`` users."""
    unbounded = cohort_daily_frame.loc[cohort_daily_frame["window"] == "unbounded"]
    expected = {
        "product_view": int(unbounded["viewers"].sum()) if not unbounded.empty else 0,
        "cart": int(unbounded["carters"].sum()) if not unbounded.empty else 0,
        "purchase": int(unbounded["purchasers"].sum()) if not unbounded.empty else 0,
    }
    for stage, actual in expected.items():
        published_rows = summary.loc[summary["stage"] == stage, "users"]
        if published_rows.empty:
            continue
        published = int(published_rows.iloc[0])
        if published != actual:
            raise ValueError(
                f"Unbounded cohort {stage} users ({actual}) do not match funnel_summary ({published})"
            )


def _as_dates(values: pd.Series) -> pd.Series:
    return pd.to_datetime(values, utc=True, errors="coerce").dt.date


def slice_cohort(cohort: pd.DataFrame, start: date, end: date, window: str) -> pd.DataFrame:
    frame = cohort.loc[cohort["window"] == window].copy()
    if frame.empty:
        return frame
    dates = _as_dates(frame["cohort_date"])
    return frame.loc[(dates >= start) & (dates <= end)].copy()


def previous_period(start: date, end: date, data_min: date) -> tuple[date, date] | None:
    length = (end - start).days + 1
    if length <= 0:
        return None
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    if prev_start < data_min:
        return None
    return prev_start, prev_end


def trend_frame(
    cohort: pd.DataFrame,
    grain: str,
    selection_start: date,
    selection_end: date,
    data_max: pd.Timestamp,
) -> pd.DataFrame:
    """Sum cohort counts by day or Monday-start week, then divide.

    A week is partial when the selection or the last observed timestamp clips it.
    The last observed UTC day is partial when the log ends before that day closes.
    """
    columns = ["period_start", "period_end", *COUNT_COLUMNS, "add_to_cart_rate", "cart_to_purchase_rate", "visitor_to_purchase_rate", "partial"]
    if cohort.empty:
        return pd.DataFrame(columns=columns)
    frame = cohort.copy()
    frame["period_day"] = pd.to_datetime(frame["cohort_date"], utc=True).dt.floor("D")
    if grain == "weekly":
        frame["period_start"] = frame["period_day"] - pd.to_timedelta(frame["period_day"].dt.dayofweek, unit="D")
        frame["period_end"] = frame["period_start"] + pd.Timedelta(days=6)
    else:
        frame["period_start"] = frame["period_day"]
        frame["period_end"] = frame["period_day"]
    grouped = (
        frame.groupby(["period_start", "period_end"], sort=True)[COUNT_COLUMNS]
        .sum()
        .reset_index()
    )
    grouped = _attach_rates(grouped)
    data_max = pd.to_datetime(data_max, utc=True)
    last_day = data_max.floor("D")
    last_day_open = data_max < (last_day + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1))
    if grain == "weekly":
        grouped["partial"] = (
            (grouped["period_start"].dt.date < selection_start)
            | (grouped["period_end"].dt.date > selection_end)
            | (grouped["period_end"] + pd.Timedelta(days=1) - pd.Timedelta(milliseconds=1) > data_max)
        )
    else:
        grouped["partial"] = last_day_open & (grouped["period_start"] == last_day)
    for column in COUNT_COLUMNS:
        grouped[column] = grouped[column].astype("int64")
    return grouped


def weekday_performance(cohort: pd.DataFrame) -> pd.DataFrame:
    columns = ["weekday", *COUNT_COLUMNS, "add_to_cart_rate", "cart_to_purchase_rate", "visitor_to_purchase_rate"]
    if cohort.empty:
        return pd.DataFrame(columns=columns)
    frame = cohort.copy()
    dates = pd.to_datetime(frame["cohort_date"], utc=True)
    frame["weekday"] = dates.dt.day_name()
    grouped = frame.groupby("weekday", sort=False)[COUNT_COLUMNS].sum()
    grouped = grouped.reindex(WEEKDAY_ORDER).fillna(0).reset_index()
    grouped = _attach_rates(grouped)
    for column in COUNT_COLUMNS:
        grouped[column] = grouped[column].astype("int64")
    return grouped


def abandonment_table(viewers: int, carters: int, purchasers: int) -> pd.DataFrame:
    rows = [
        {
            "transition": "Product view → cart",
            "users_entering": viewers,
            "users_progressing": carters,
            "users_lost": viewers - carters,
            "abandonment_rate": None if viewers <= 0 else (viewers - carters) / viewers,
        },
        {
            "transition": "Cart → purchase",
            "users_entering": carters,
            "users_progressing": purchasers,
            "users_lost": carters - purchasers,
            "abandonment_rate": None if carters <= 0 else (carters - purchasers) / carters,
        },
    ]
    return pd.DataFrame(rows)


def scenario_additional_users(users_entering: int, points: float = 0.005) -> float:
    """Arithmetic gain if the step rate were ``points`` higher. Not a causal estimate."""
    if users_entering <= 0:
        return 0.0
    return users_entering * points


def histogram_quantile(
    left: np.ndarray,
    right: np.ndarray,
    users: np.ndarray,
    quantile: float,
    overflow: np.ndarray | None = None,
) -> float | None:
    """Interpolate a quantile inside histogram bins. Overflow returns its left edge."""
    if users.size == 0 or int(users.sum()) <= 0:
        return None
    target = float(quantile) * float(users.sum())
    consumed = 0.0
    for bin_left, bin_right, count, is_overflow in zip(left, right, users, overflow if overflow is not None else np.zeros(len(users))):
        count = float(count)
        if count <= 0:
            continue
        if consumed + count >= target:
            if bool(is_overflow) or not np.isfinite(bin_right) or bin_right <= bin_left:
                return float(bin_left)
            fraction = (target - consumed) / count
            return float(bin_left) + fraction * (float(bin_right) - float(bin_left))
        consumed += count
    return float(left[-1])


def aggregate_latency(bins: pd.DataFrame, start: date, end: date, window: str, metric: str) -> pd.DataFrame:
    columns = ["bin_order", "bin_label", "bin_left_hours", "bin_right_hours", "users", "is_overflow"]
    if bins.empty:
        return pd.DataFrame(columns=columns)
    frame = bins.loc[(bins["window"] == window) & (bins["metric"] == metric)].copy()
    if frame.empty:
        return pd.DataFrame(columns=columns)
    dates = _as_dates(frame["cohort_date"])
    frame = frame.loc[(dates >= start) & (dates <= end)]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    grouped = (
        frame.groupby(["bin_order", "bin_label", "bin_left_hours", "bin_right_hours", "is_overflow"], dropna=False)["users"]
        .sum()
        .reset_index()
        .sort_values("bin_order")
    )
    grouped["users"] = grouped["users"].astype("int64")
    return grouped[columns].reset_index(drop=True)


def activity_heatmap(hourly: pd.DataFrame, start: date, end: date, stage: str | None = None) -> pd.DataFrame:
    """Sum event volume onto weekday and hour. This is not a conversion rate."""
    columns = ["weekday", "hour", "events"]
    if hourly.empty:
        return pd.DataFrame(columns=columns)
    frame = hourly.copy()
    dates = _as_dates(frame["event_date"])
    frame = frame.loc[(dates >= start) & (dates <= end)]
    if stage and stage != "all":
        frame = frame.loc[frame["stage"] == stage]
    if frame.empty:
        return pd.DataFrame(columns=columns)
    event_dates = pd.to_datetime(frame["event_date"], utc=True)
    frame["weekday"] = event_dates.dt.day_name()
    grouped = frame.groupby(["weekday", "hour"], sort=False)["events"].sum().reset_index()
    grouped["events"] = grouped["events"].astype("int64")
    return grouped


def retention_for_range(retention: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    """Keep cohort weeks that overlap the selected first-view dates."""
    if retention.empty:
        return retention.copy()
    frame = retention.copy()
    week_start = pd.to_datetime(frame["cohort_week"], utc=True).dt.date
    week_end = (pd.to_datetime(frame["cohort_week"], utc=True) + pd.Timedelta(days=6)).dt.date
    overlap = (week_start <= end) & (week_end >= start)
    return frame.loc[overlap].copy()


def journey_totals(paths: pd.DataFrame, start: date, end: date, window: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return in-cohort path counts and paths for visitors who never viewed a product."""
    columns = ["path", "users"]
    if paths.empty:
        empty = pd.DataFrame(columns=columns)
        return empty, empty
    frame = paths.loc[paths["window"] == window].copy()
    outside = (
        frame.loc[frame["cohort_date"].fillna("").astype(str).str.len() == 0]
        .groupby("path", sort=False)["users"]
        .sum()
        .reset_index()
    )
    inside = frame.loc[frame["cohort_date"].fillna("").astype(str).str.len() > 0].copy()
    dates = _as_dates(inside["cohort_date"])
    inside = inside.loc[(dates >= start) & (dates <= end)]
    inside = inside.groupby("path", sort=False)["users"].sum().reset_index()
    inside["users"] = inside["users"].astype("int64")
    if not outside.empty:
        outside["users"] = outside["users"].astype("int64")
    return inside, outside
