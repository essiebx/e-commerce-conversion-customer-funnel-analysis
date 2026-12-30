"""Page renderers for Retaillytics workspace and system views."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent

EVENT_FILE_CANDIDATES = [
    ROOT / "data" / "processed" / "ecommerce_funnel_events_clean.csv",
    ROOT / "data" / "ecommerce_funnel_events_clean.csv",
    ROOT / "reports" / "ecommerce_funnel_events_clean.csv",
]

WEEKDAY_ORDER = [
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
]

STAGE_SHORT = {
    "product_view": "View",
    "cart": "Cart",
    "purchase": "Purchase",
}


def _resolve_events_file() -> Path | None:
    for candidate in EVENT_FILE_CANDIDATES:
        if candidate.exists():
            return candidate
    return None


def _events_mtime() -> float:
    path = _resolve_events_file()
    return path.stat().st_mtime if path else 0.0


@st.cache_data(ttl=600)
def load_clean_events_sample(max_rows: int = 250_000, mtime: float = 0.0) -> pd.DataFrame:
    del mtime
    path = _resolve_events_file()
    if path is None:
        return pd.DataFrame()

    header = pd.read_csv(path, nrows=1).columns.tolist()
    col_map: dict[str, str] = {}

    for target, aliases in {
        "visitor_id": ["visitor_id", "user_id", "visitorid", "userid", "client_id"],
        "event_type": ["event_type", "event", "stage", "action", "event_name"],
        "event_timestamp_utc": [
            "event_timestamp_utc",
            "event_timestamp",
            "timestamp_utc",
            "timestamp",
            "event_time",
            "ts",
        ],
    }.items():
        for alias in aliases:
            if alias in header:
                col_map[alias] = target
                break

    if not {"visitor_id", "event_type"}.issubset(col_map.values()):
        return pd.DataFrame()

    df = pd.read_csv(path, usecols=list(col_map.keys()), nrows=max_rows).rename(columns=col_map)
    if "event_timestamp_utc" in df.columns:
        df["ts"] = pd.to_datetime(df["event_timestamp_utc"], utc=True, errors="coerce")
        df = df.dropna(subset=["ts"]).sort_values(["visitor_id", "ts"])
    else:
        df["ts"] = pd.Timestamp("1970-01-01", tz="UTC")
    return df


def _build_journey_paths(events_df: pd.DataFrame, max_depth: int) -> pd.DataFrame:
    if events_df.empty:
        return pd.DataFrame()
    sub = events_df[events_df["event_type"].isin(STAGE_SHORT.keys())].copy()
    if sub.empty:
        return pd.DataFrame()

    sub = sub.sort_values(["visitor_id", "ts"], kind="mergesort")
    sub["step_label"] = sub["event_type"].map(STAGE_SHORT)
    sub["_step_rank"] = sub.groupby("visitor_id", observed=True).cumcount()

    capped = sub.loc[sub["_step_rank"] < max_depth]
    steps_s = capped.groupby("visitor_id", observed=True)["step_label"].agg(" -> ".join)
    path_len_s = capped.groupby("visitor_id", observed=True)["step_label"].size()
    first_ts_s = sub.groupby("visitor_id", observed=True)["ts"].min()
    purch_sub = sub.loc[sub["event_type"] == "purchase"]
    last_purch_ts_s = pd.Series(pd.NaT, index=steps_s.index, dtype=first_ts_s.dtype)
    if not purch_sub.empty:
        purch_last = purch_sub.groupby("visitor_id", observed=True)["ts"].max()
        has_purch_s = pd.Series(steps_s.index.isin(purch_last.index), index=steps_s.index)
        last_purch_ts_s = purch_last.reindex(steps_s.index)
    else:
        has_purch_s = pd.Series(False, index=steps_s.index)

    user_paths = pd.DataFrame(
        {
            "visitor_id": steps_s.index,
            "path_str": steps_s.to_numpy(),
            "path_length": path_len_s.reindex(steps_s.index).to_numpy(),
            "has_purchase": has_purch_s.to_numpy(),
            "first_ts": first_ts_s.reindex(steps_s.index).to_numpy(),
            "last_purchase_ts": last_purch_ts_s.to_numpy(),
        }
    )
    user_paths["hours_to_purchase"] = (
        user_paths["last_purchase_ts"] - user_paths["first_ts"]
    ).dt.total_seconds() / 3600.0

    summary = (
        user_paths.groupby(["path_str", "has_purchase"], as_index=False)
        .agg(
            users=("visitor_id", "count"),
            avg_path_length=("path_length", "mean"),
            median_hours_to_purchase=("hours_to_purchase", "median"),
        )
        .sort_values("users", ascending=False)
    )
    return summary


def render_customer_journeys_page(
    funnel: pd.DataFrame,
    latency_summary: pd.DataFrame,
    palette: dict[str, str],
    style_chart_fn,
    kpi_card_fn,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Customer Journeys</div>
            <p class="rl-subtitle">Explore frequent event sequences, purchase-associated vs. non-converting paths, path length, and time to transaction.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns([1.2, 1.2, 1.6])
    with c1:
        max_depth = st.slider("Max path depth (steps)", min_value=2, max_value=6, value=4)
    with c2:
        top_n = st.slider("Top paths to display", min_value=5, max_value=20, value=10)
    with c3:
        path_filter = st.selectbox(
            "Journey outcome filter",
            ["All paths", "Purchase-associated only", "Non-converting only"],
        )

    events_df = load_clean_events_sample(max_rows=250_000, mtime=_events_mtime())
    paths_df = _build_journey_paths(events_df, max_depth=max_depth)

    if paths_df.empty:
        st.info(
            "Detailed event sequence paths require a clean events file with visitor and event columns. "
            "Showing aggregate stage progression and purchase latency from reports/."
        )
        if not funnel.empty:
            st.dataframe(funnel, use_container_width=True, hide_index=True)
        if not latency_summary.empty:
            st.dataframe(latency_summary, use_container_width=True, hide_index=True)
        return

    filtered = paths_df.copy()
    if path_filter == "Purchase-associated only":
        filtered = filtered[filtered["has_purchase"]]
    elif path_filter == "Non-converting only":
        filtered = filtered[~filtered["has_purchase"]]

    top_paths = filtered.head(top_n).copy()

    purch_users = int(paths_df[paths_df["has_purchase"]]["users"].sum())
    total_users = int(paths_df["users"].sum())
    avg_len = float(
        (paths_df["avg_path_length"] * paths_df["users"]).sum() / max(total_users, 1)
    )
    med_hrs = paths_df[paths_df["has_purchase"]]["median_hours_to_purchase"].median()

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card_fn(
            "Sampled Journey Users",
            f"{total_users:,}",
            f"Up to {max_depth} steps per user",
            "Users evaluated from sampled chronological events.",
            value_color=palette["navy"],
        )
    with k2:
        kpi_card_fn(
            "Purchase-Associated Users",
            f"{purch_users:,}",
            f"{(purch_users / max(total_users, 1)):.1%} of sampled users",
            "Users whose sequence includes at least one purchase event.",
            value_color=palette["teal"],
        )
    with k3:
        kpi_card_fn(
            "Average Path Length",
            f"{avg_len:.2f}",
            "Capped at selected depth",
            "Mean number of recorded funnel events per user sequence.",
        )
    with k4:
        med_str = f"{med_hrs:.1f}h" if pd.notna(med_hrs) else "N/A"
        kpi_card_fn(
            "Median Time to Purchase",
            med_str,
            "From first event to purchase",
            "Median elapsed hours across converting journeys in sample.",
            value_color=palette["blue"],
        )

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    left, right = st.columns([1.25, 1.0])

    with left:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Journey Flow Diagram (Sankey)</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-caption">Teal links indicate purchase-associated journeys; muted slate indicates non-converting flows</div>',
            unsafe_allow_html=True,
        )

        node_labels: list[str] = []
        node_idx: dict[str, int] = {}

        def get_node(name: str) -> int:
            if name not in node_idx:
                node_idx[name] = len(node_labels)
                node_labels.append(name)
            return node_idx[name]

        link_sources: list[int] = []
        link_targets: list[int] = []
        link_values: list[int] = []
        link_colors: list[str] = []

        for _, row in top_paths.iterrows():
            steps = [s.strip() for s in str(row["path_str"]).split(" -> ") if s.strip()]
            is_purch = bool(row["has_purchase"])
            color = "rgba(20, 184, 166, 0.55)" if is_purch else "rgba(100, 116, 139, 0.30)"
            cnt = int(row["users"])
            for idx in range(len(steps) - 1):
                src = get_node(f"Step {idx + 1}: {steps[idx]}")
                dst = get_node(f"Step {idx + 2}: {steps[idx + 1]}")
                link_sources.append(src)
                link_targets.append(dst)
                link_values.append(cnt)
                link_colors.append(color)

        if link_values:
            sankey_fig = go.Figure(
                go.Sankey(
                    node=dict(
                        pad=14,
                        thickness=16,
                        label=node_labels,
                        color=palette["navy"],
                    ),
                    link=dict(
                        source=link_sources,
                        target=link_targets,
                        value=link_values,
                        color=link_colors,
                    ),
                )
            )
            style_chart_fn(sankey_fig, height=340)
            st.plotly_chart(sankey_fig, use_container_width=True)
        else:
            st.info("No multi-step transitions match the current filter.")
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Top Event Paths & Timing</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-caption">Frequency, average step length, and median hours to purchase</div>',
            unsafe_allow_html=True,
        )
        table_df = top_paths.copy()
        table_df["Outcome"] = table_df["has_purchase"].map(
            {True: "Purchase", False: "Non-converting"}
        )
        disp = table_df[
            ["path_str", "Outcome", "users", "avg_path_length", "median_hours_to_purchase"]
        ].rename(
            columns={
                "path_str": "Event Path",
                "users": "Users",
                "avg_path_length": "Avg Steps",
                "median_hours_to_purchase": "Median Hrs to Buy",
            }
        )
        st.dataframe(
            disp.style.format(
                {
                    "Users": "{:,}",
                    "Avg Steps": "{:.2f}",
                    "Median Hrs to Buy": "{:.1f}",
                }
            ),
            use_container_width=True,
            hide_index=True,
        )
        st.markdown("</div>", unsafe_allow_html=True)


def render_audience_cohorts_page(
    repeat_buyer_df: pd.DataFrame,
    palette: dict[str, str],
    style_chart_fn,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Audience & Cohorts</div>
            <p class="rl-subtitle">Returning vs. first-time buyer composition within the Retailrocket observation window, cohort retention, and engagement frequency.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.info(
        "Observation Window Cohort Note: Retailrocket captures a bounded observation period rather than an "
        "infinite customer history. Buyers labeled 'first-time' had a single recorded purchase inside this window, "
        "and repeat buyers had two or more."
    )

    left, right = st.columns([1.0, 1.2])
    with left:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">First-Time vs. Repeat Purchasers (In-Window)</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="section-caption">Buyer breakdown from repeat_buyer_summary.csv</div>',
            unsafe_allow_html=True,
        )

        if not repeat_buyer_df.empty and {"metric", "count"}.issubset(repeat_buyer_df.columns):
            sub = repeat_buyer_df[
                repeat_buyer_df["metric"].isin(
                    ["First-Time Purchasers (1 order)", "Repeat Purchasers (2+ orders)"]
                )
            ]
            if not sub.empty:
                fig = go.Figure(
                    go.Bar(
                        x=sub["metric"],
                        y=sub["count"],
                        marker_color=[palette["blue"], palette["teal"]][: len(sub)],
                    )
                )
                style_chart_fn(fig, height=280)
                st.plotly_chart(fig, use_container_width=True)
            st.dataframe(repeat_buyer_df, use_container_width=True, hide_index=True)
        else:
            st.info(
                "Run python scripts/analyze_funnel.py to generate reports/repeat_buyer_summary.csv."
            )
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Weekly Cohort Retention Heatmap</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="section-caption">Share of cohort visitors active in subsequent weeks (pale to dark teal)</div>',
            unsafe_allow_html=True,
        )

        events_df = load_clean_events_sample(max_rows=250_000, mtime=_events_mtime())
        if not events_df.empty and "ts" in events_df.columns:
            edf = events_df[["visitor_id", "ts"]].drop_duplicates().copy()
            edf["activity_week"] = edf["ts"].dt.to_period("W").dt.start_time
            first_wk = (
                edf.groupby("visitor_id", as_index=False)["activity_week"]
                .min()
                .rename(columns={"activity_week": "cohort_week"})
            )
            edf = edf.merge(first_wk, on="visitor_id", how="inner")
            edf["week_offset"] = ((edf["activity_week"] - edf["cohort_week"]).dt.days // 7).clip(
                lower=0, upper=6
            )

            cohort_sizes = edf[edf["week_offset"] == 0].groupby("cohort_week")["visitor_id"].nunique()
            active_counts = (
                edf.groupby(["cohort_week", "week_offset"])["visitor_id"]
                .nunique()
                .unstack(fill_value=0)
            )
            retention_matrix = active_counts.div(cohort_sizes, axis=0).tail(8)

            pale_to_dark_teal = [[0.0, "#F0FDFA"], [0.5, "#5EEAD4"], [1.0, "#0F766E"]]
            ret_fig = go.Figure(
                go.Heatmap(
                    z=retention_matrix.values,
                    x=[f"Week +{int(c)}" for c in retention_matrix.columns],
                    y=[d.strftime("%Y-%m-%d") for d in retention_matrix.index],
                    colorscale=pale_to_dark_teal,
                    zmin=0.0,
                    zmax=1.0,
                )
            )
            ret_fig.update_yaxes(autorange="reversed")
            style_chart_fn(ret_fig, height=320)
            st.plotly_chart(ret_fig, use_container_width=True)
        else:
            st.info(
                "Cohort retention heatmap requires a clean events CSV with visitor and timestamp columns."
            )
        st.markdown("</div>", unsafe_allow_html=True)

    events_df = load_clean_events_sample(max_rows=250_000, mtime=_events_mtime())
    if not events_df.empty:
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Visitor Event Frequency Distribution</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="section-caption">Number of recorded events per visitor (capped at 20+ for readability)</div>',
            unsafe_allow_html=True,
        )
        freq = events_df.groupby("visitor_id").size().clip(upper=20)
        freq_counts = freq.value_counts().sort_index().reset_index()
        freq_counts.columns = ["events_per_visitor", "visitors"]
        freq_fig = px.bar(
            freq_counts,
            x="events_per_visitor",
            y="visitors",
            color_discrete_sequence=[palette["teal"]],
        )
        style_chart_fn(freq_fig, height=260)
        st.plotly_chart(freq_fig, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)


def render_product_analytics_page(
    item_perf: pd.DataFrame,
    palette: dict[str, str],
    style_chart_fn,
    kpi_card_fn,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Product Analytics</div>
            <p class="rl-subtitle">Ranked product engagement and conversion by item ID (raw Retailrocket logs do not provide category names).</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if item_perf.empty:
        st.info("Run python scripts/analyze_funnel.py to generate reports/item_performance.csv.")
        return

    df = item_perf.copy()
    search_query = st.text_input("Search by Item ID", placeholder="e.g., 461686").strip()
    if search_query and "item_id" in df.columns:
        df = df[df["item_id"].astype(str).str.contains(search_query, case=False, na=False)]

    sort_col = st.selectbox(
        "Rank products by",
        options=[
            col
            for col in [
                "product_views",
                "cart_additions",
                "transactions",
                "add_to_cart_rate",
                "purchase_conversion_rate",
            ]
            if col in df.columns
        ],
    )
    df = df.sort_values(sort_col, ascending=False)

    top_views = (
        int(df["product_views"].max()) if "product_views" in df.columns and not df.empty else 0
    )
    top_carts = (
        int(df["cart_additions"].max()) if "cart_additions" in df.columns and not df.empty else 0
    )
    top_tx = int(df["transactions"].max()) if "transactions" in df.columns and not df.empty else 0

    k1, k2, k3 = st.columns(3)
    with k1:
        kpi_card_fn(
            "Tracked Items in Report",
            f"{len(df):,}",
            "Filtered item catalog rows",
            "Items included in item_performance.csv.",
        )
    with k2:
        kpi_card_fn(
            "Peak Item Views",
            f"{top_views:,}",
            "Highest single-item view count",
            "Maximum product views across matched items.",
            value_color=palette["navy"],
        )
    with k3:
        kpi_card_fn(
            "Peak Item Carts / Tx",
            f"{top_carts:,} / {top_tx:,}",
            "Max cart additions / purchases",
            "Peak cart and purchase activity among matched items.",
            value_color=palette["teal"],
        )

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    st.markdown('<div class="rl-card">', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-title">Product Engagement & Conversion Table</div>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<div class="section-caption">Embedded progress bars indicate relative intensity across matched item IDs</div>',
        unsafe_allow_html=True,
    )

    col_config = {}
    if "product_views" in df.columns:
        col_config["product_views"] = st.column_config.ProgressColumn(
            "Views",
            format="%d",
            min_value=0,
            max_value=max(int(df["product_views"].max()), 1),
        )
    if "cart_additions" in df.columns:
        col_config["cart_additions"] = st.column_config.ProgressColumn(
            "Cart Additions",
            format="%d",
            min_value=0,
            max_value=max(int(df["cart_additions"].max()), 1),
        )
    if "transactions" in df.columns:
        col_config["transactions"] = st.column_config.ProgressColumn(
            "Transactions",
            format="%d",
            min_value=0,
            max_value=max(int(df["transactions"].max()), 1),
        )
    if "add_to_cart_rate" in df.columns:
        col_config["add_to_cart_rate"] = st.column_config.NumberColumn(
            "ATC Rate", format="%.2%%"
        )
    if "purchase_conversion_rate" in df.columns:
        col_config["purchase_conversion_rate"] = st.column_config.NumberColumn(
            "Purchase Conv.", format="%.2%%"
        )

    st.dataframe(df, column_config=col_config, use_container_width=True, hide_index=True)
    st.markdown("</div>", unsafe_allow_html=True)


def render_behavioral_trends_page(
    heatmap: pd.DataFrame,
    daily_trends: pd.DataFrame,
    latency_summary: pd.DataFrame,
    palette: dict[str, str],
    style_chart_fn,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Behavioral Trends</div>
            <p class="rl-subtitle">Activity timing heatmaps, conversion and event volume trends, and purchase latency distribution.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    row1_left, row1_right = st.columns([1.1, 1.0])
    with row1_left:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Day x Hour Activity Heatmap (UTC)</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="section-caption">Neutral background to teal intensity scale</div>',
            unsafe_allow_html=True,
        )

        if not heatmap.empty and {"day_of_week", "hour_utc", "total_events"}.issubset(heatmap.columns):
            pivot = heatmap.pivot(index="day_of_week", columns="hour_utc", values="total_events")
            pivot = pivot.reindex([d for d in WEEKDAY_ORDER if d in pivot.index])
            teal_scale = [[0.0, "#F8FAFC"], [0.5, "#99F6E4"], [1.0, palette["teal"]]]
            fig = go.Figure(
                go.Heatmap(
                    z=pivot.values,
                    x=[f"{int(h):02d}:00" for h in pivot.columns],
                    y=pivot.index.tolist(),
                    colorscale=teal_scale,
                )
            )
            fig.update_yaxes(autorange="reversed")
            style_chart_fn(fig, height=320)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Heatmap data (reports/activity_heatmap.csv) is not available.")
        st.markdown("</div>", unsafe_allow_html=True)

    with row1_right:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Purchase Latency Distribution</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            '<div class="section-caption">Share of attributed users by elapsed time bucket</div>',
            unsafe_allow_html=True,
        )

        if not latency_summary.empty and {
            "transition",
            "bucket_label",
            "share_of_users",
        }.issubset(latency_summary.columns):
            transitions = latency_summary["transition"].unique().tolist()
            chosen = st.selectbox("Stage transition", transitions)
            sub = latency_summary[latency_summary["transition"] == chosen]
            if "bucket_order" in sub.columns:
                sub = sub.sort_values("bucket_order")
            lat_fig = go.Figure(
                go.Bar(
                    x=sub["bucket_label"],
                    y=sub["share_of_users"],
                    marker_color=palette["teal"],
                )
            )
            lat_fig.update_yaxes(tickformat=".0%")
            style_chart_fn(lat_fig, height=280)
            st.plotly_chart(lat_fig, use_container_width=True)
        else:
            st.info("Latency summary (reports/purchase_latency_summary.csv) is not available.")
        st.markdown("</div>", unsafe_allow_html=True)

    if not daily_trends.empty and "period_start" in daily_trends.columns:
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Conversion & Event Trend Over Time</div>',
            unsafe_allow_html=True,
        )
        tdf = daily_trends.copy()
        tdf["dt"] = pd.to_datetime(tdf["period_start"], utc=True, errors="coerce")
        fig = go.Figure()
        if "overall_conversion_rate" in tdf.columns:
            fig.add_trace(
                go.Scatter(
                    x=tdf["dt"],
                    y=tdf["overall_conversion_rate"],
                    name="Overall Conversion",
                    line=dict(color=palette["teal"], width=2.2),
                )
            )
        if "view_to_cart_rate" in tdf.columns:
            fig.add_trace(
                go.Scatter(
                    x=tdf["dt"],
                    y=tdf["view_to_cart_rate"],
                    name="View -> Cart",
                    line=dict(color=palette["blue"], width=2),
                )
            )
        fig.update_yaxes(tickformat=".2%")
        style_chart_fn(fig, height=290)
        st.plotly_chart(fig, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)


def render_experiment_lab_page(
    experiments: pd.DataFrame,
    transitions: pd.DataFrame,
    palette: dict[str, str],
    style_chart_fn,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Experiment Lab</div>
            <p class="rl-subtitle">Bottleneck rankings, impact-versus-effort scoring, and evidence-backed hypotheses (no fabricated A/B test results).</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    left, right = st.columns([1.1, 1.0])
    with left:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Impact vs. Effort Matrix</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-caption">Prioritized hypotheses mapped by expected impact and implementation effort</div>',
            unsafe_allow_html=True,
        )

        if not experiments.empty and {"effort_score", "impact_score"}.issubset(experiments.columns):
            color_col = "priority_tier" if "priority_tier" in experiments.columns else None
            label_col = "initiative" if "initiative" in experiments.columns else None
            fig = px.scatter(
                experiments,
                x="effort_score",
                y="impact_score",
                color=color_col,
                text=label_col,
                color_discrete_map={
                    "P1 - Immediate": palette["coral"],
                    "P1 - High": palette["teal"],
                    "P2 - Quick Win": palette["amber"],
                    "P2 - Medium": palette["blue"],
                },
            )
            fig.update_traces(textposition="top center")
            style_chart_fn(fig, height=320)
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("Experiment matrix (reports/experiment_opportunities.csv) is not yet generated.")
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Funnel Bottleneck Ranking</div>', unsafe_allow_html=True
        )
        st.markdown(
            '<div class="section-caption">Ordered by user drop-off volume</div>', unsafe_allow_html=True
        )
        if not transitions.empty:
            ranked = transitions.sort_values("abandoned_users", ascending=False)[
                ["transition", "entering_users", "abandoned_users", "abandonment_rate"]
            ].rename(
                columns={
                    "transition": "Transition",
                    "entering_users": "Entering Users",
                    "abandoned_users": "Lost Users",
                    "abandonment_rate": "Drop-Off Rate",
                }
            )
            st.dataframe(
                ranked.style.format(
                    {
                        "Entering Users": "{:,}",
                        "Lost Users": "{:,}",
                        "Drop-Off Rate": "{:.2%}",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    st.markdown('<div class="rl-card">', unsafe_allow_html=True)
    st.markdown(
        '<div class="section-title">Evidence-Backed Hypothesis Backlog</div>', unsafe_allow_html=True
    )
    st.markdown(
        '<div class="section-caption">Proposed experiments tied to observed funnel friction; empirical A/B outcomes are not simulated</div>',
        unsafe_allow_html=True,
    )
    if not experiments.empty:
        st.dataframe(experiments, use_container_width=True, hide_index=True)
    else:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Bottleneck": "Product View -> Add to Cart",
                        "Hypothesis": "Clearer stock, pricing, and specification details reduce hesitation on product pages.",
                        "Proposed Experiment": "Test structured key specs and availability cues above the fold on high-view items.",
                        "Target Metric": "View-to-Cart Rate",
                    },
                    {
                        "Bottleneck": "Add to Cart -> Transaction",
                        "Hypothesis": "Streamlined cart review and fewer distractions lower post-cart drop-off.",
                        "Proposed Experiment": "Test simplified cart summary with persistent item counts and clear checkout CTA.",
                        "Target Metric": "Cart-to-Purchase Rate",
                    },
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    st.markdown("</div>", unsafe_allow_html=True)


def render_data_quality_page(
    quality_df: pd.DataFrame,
    repeat_buyer_df: pd.DataFrame,
    manifest: dict,
    kpi_card_fn,
    palette: dict[str, str],
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Data Quality</div>
            <p class="rl-subtitle">Pipeline ingestion status, record audit checks, visitor coverage, and manifest metadata.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card_fn(
            "Events Ingested",
            f"{int(manifest.get('total_events', 0)):,}",
            "Filtered funnel stage records",
            "Total events included in the generated report snapshot.",
            value_color=palette["navy"],
        )
    with k2:
        kpi_card_fn(
            "Unique Visitors",
            f"{int(manifest.get('unique_visitors', 0)):,}",
            "Distinct user IDs",
            "Unique visitors across chronological funnel stages.",
            value_color=palette["teal"],
        )
    with k3:
        kpi_card_fn(
            "Attribution Window",
            f"{int(manifest.get('attribution_window_hours', 168))}h",
            "Strict chronological order",
            "Maximum hours allowed between sequential funnel transitions.",
        )
    with k4:
        kpi_card_fn(
            "Snapshot Status",
            "Ready" if manifest else "Missing",
            str(manifest.get("generated_at_utc", "No manifest.json"))[:19],
            "Report artifact generation status from analyze_funnel.py.",
            value_color=palette["teal"] if manifest else palette["coral"],
        )

    st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
    left, right = st.columns([1.15, 1.0])
    with left:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Data Quality Audit Summary</div>', unsafe_allow_html=True)
        if not quality_df.empty:
            st.dataframe(quality_df, use_container_width=True, hide_index=True)
        else:
            st.info("No reports/data_quality_summary.csv found.")
        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-title">Buyer Cohort & Manifest Details</div>', unsafe_allow_html=True
        )
        if not repeat_buyer_df.empty:
            st.dataframe(repeat_buyer_df, use_container_width=True, hide_index=True)
        if manifest:
            st.json(manifest)
        st.markdown("</div>", unsafe_allow_html=True)


def render_settings_page(manifest: dict) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Settings</div>
            <p class="rl-subtitle">Active attribution rules, workspace directories, and dataset constraints.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )
    st.markdown('<div class="rl-card">', unsafe_allow_html=True)
    st.markdown('<div class="section-title">Runtime & Data Boundaries</div>', unsafe_allow_html=True)
    st.write("Report artifacts directory: reports")
    st.write("Processed events file: data/processed/ecommerce_funnel_events_clean.csv")
    st.write(
        f"Attribution window: {int(manifest.get('attribution_window_hours', 168))} hours chronological progression"
    )
    st.write(
        "Monetary currency values, client device types, traffic channels, and product category names are not fabricated when absent from source data."
    )
    st.markdown("</div>", unsafe_allow_html=True)