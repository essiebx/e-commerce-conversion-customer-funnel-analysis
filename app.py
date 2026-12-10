"""Retaillytics: Executive E-Commerce Conversion & Customer Funnel Analytics."""
from __future__ import annotations

from pages_retaillytics import (
    render_audience_cohorts_page,
    render_behavioral_trends_page,
    render_customer_journeys_page,
    render_data_quality_page,
    render_experiment_lab_page,
    render_product_analytics_page,
    render_settings_page,
)


import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
REPORTS_PATH = ROOT / "reports"

PALETTE = {
    "navy": "#14263D",
    "blue": "#2563EB",
    "teal": "#14B8A6",
    "teal_soft": "#E6FAF7",
    "teal_dark": "#0F766E",
    "coral": "#F97360",
    "amber": "#F4B942",
    "bg": "#F1F5F9",
    "surface": "#FFFFFF",
    "slate": "#64748B",
    "border": "#E2E8F0",
}

WORKSPACE_PAGES = [
    "Overview",
    "Conversion Funnel",
    "Customer Journeys",
    "Audience & Cohorts",
    "Product Analytics",
    "Behavioral Trends",
    "Experiment Lab",
]

SYSTEM_PAGES = [
    "Data Quality",
    "Settings",
]


@st.cache_data(ttl=300)
def load_csv_cached(filename: str, mtime: float) -> pd.DataFrame:
    del mtime
    path = REPORTS_PATH / filename
    if not path.exists():
        return pd.DataFrame()
    return pd.read_csv(path)


def file_mtime(filename: str) -> float:
    path = REPORTS_PATH / filename
    return path.stat().st_mtime if path.exists() else 0.0


def inject_retaillytics_css() -> None:
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

        html, body, [class*="css"] {{
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
            color: {PALETTE["navy"]};
        }}

        .stApp {{
            background-color: {PALETTE["bg"]};
        }}

        .block-container {{
            padding: 1.75rem 2rem 2.5rem 2rem;
            max-width: 1440px;
        }}

        /* Sidebar styling */
        section[data-testid="stSidebar"] {{
            width: 245px !important;
            min-width: 245px !important;
            max-width: 245px !important;
            background-color: {PALETTE["surface"]};
            border-right: 1px solid {PALETTE["border"]};
        }}

        section[data-testid="stSidebar"] .block-container {{
            padding: 1.25rem 1rem;
        }}

        .brand-box {{
            padding-bottom: 1rem;
            margin-bottom: 1rem;
            border-bottom: 1px solid {PALETTE["border"]};
        }}

        .brand-name {{
            font-size: 1.2rem;
            font-weight: 700;
            color: {PALETTE["navy"]};
            letter-spacing: -0.02em;
            line-height: 1.2;
        }}

        .brand-sub {{
            font-size: 0.78rem;
            color: {PALETTE["slate"]};
            margin-top: 0.15rem;
        }}

        .live-pill {{
            display: inline-flex;
            align-items: center;
            gap: 0.35rem;
            margin-top: 0.55rem;
            padding: 0.2rem 0.55rem;
            border-radius: 999px;
            background-color: {PALETTE["teal_soft"]};
            color: {PALETTE["teal_dark"]};
            font-size: 0.72rem;
            font-weight: 600;
        }}

        .nav-group-label {{
            font-size: 0.7rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: {PALETTE["slate"]};
            margin: 0.9rem 0 0.35rem 0.35rem;
        }}

        /* Surface cards */
        .rl-card {{
            background-color: {PALETTE["surface"]};
            border: 1px solid {PALETTE["border"]};
            border-radius: 14px;
            padding: 1.35rem 1.45rem;
            box-shadow: 0 1px 2px rgba(20, 38, 61, 0.04);
        }}

        .rl-header {{
            background-color: {PALETTE["surface"]};
            border: 1px solid {PALETTE["border"]};
            border-radius: 14px;
            padding: 1.25rem 1.5rem;
            margin-bottom: 1.25rem;
            box-shadow: 0 1px 2px rgba(20, 38, 61, 0.04);
        }}

        .rl-title {{
            font-size: 1.7rem;
            font-weight: 700;
            color: {PALETTE["navy"]};
            margin: 0;
            letter-spacing: -0.02em;
        }}

        .rl-subtitle {{
            font-size: 0.9rem;
            color: {PALETTE["slate"]};
            margin: 0.25rem 0 0 0;
        }}

        .kpi-box {{
            background-color: {PALETTE["surface"]};
            border: 1px solid {PALETTE["border"]};
            border-radius: 14px;
            padding: 1.15rem 1.25rem;
            box-shadow: 0 1px 2px rgba(20, 38, 61, 0.04);
            height: 100%;
        }}

        .kpi-label {{
            font-size: 0.76rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: {PALETTE["slate"]};
        }}

        .kpi-val {{
            font-size: 1.85rem;
            font-weight: 700;
            color: {PALETTE["navy"]};
            margin: 0.3rem 0 0.2rem 0;
            line-height: 1.15;
        }}

        .kpi-meta {{
            font-size: 0.8rem;
            color: {PALETTE["slate"]};
        }}

        .section-title {{
            font-size: 1.05rem;
            font-weight: 700;
            color: {PALETTE["navy"]};
            margin: 0 0 0.2rem 0;
        }}

        .section-caption {{
            font-size: 0.82rem;
            color: {PALETTE["slate"]};
            margin: 0 0 0.9rem 0;
        }}

        .insight-box {{
            background-color: {PALETTE["surface"]};
            border: 1px solid {PALETTE["border"]};
            border-left: 4px solid {PALETTE["coral"]};
            border-radius: 12px;
            padding: 1.1rem 1.35rem;
            margin-top: 1.25rem;
        }}

        .sidebar-footer {{
            margin-top: 1.5rem;
            padding-top: 0.9rem;
            border-top: 1px solid {PALETTE["border"]};
            font-size: 0.75rem;
            color: {PALETTE["slate"]};
            line-height: 1.45;
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def style_chart(fig: go.Figure, height: int = 320) -> go.Figure:
    fig.update_layout(
        template="plotly_white",
        paper_bgcolor=PALETTE["surface"],
        plot_bgcolor=PALETTE["surface"],
        font=dict(family="Inter, sans-serif", color=PALETTE["navy"], size=12),
        margin=dict(l=16, r=16, t=28, b=24),
        height=height,
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.02,
            xanchor="right",
            x=1.0,
        ),
    )
    fig.update_xaxes(showgrid=False, linecolor=PALETTE["border"], tickfont=dict(color=PALETTE["slate"]))
    fig.update_yaxes(gridcolor=PALETTE["border"], zerolinecolor=PALETTE["border"], tickfont=dict(color=PALETTE["slate"]))
    return fig


def kpi_card(label: str, value: str, meta: str, help_text: str, value_color: str | None = None) -> None:
    color_style = f"color: {value_color};" if value_color else ""
    st.markdown(
        f"""
        <div class="kpi-box" title="{help_text}">
            <div class="kpi-label">{label}</div>
            <div class="kpi-val" style="{color_style}">{value}</div>
            <div class="kpi-meta">{meta}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def build_stage_transitions(funnel: pd.DataFrame) -> pd.DataFrame:
    if len(funnel) < 2:
        return pd.DataFrame()
    rows = []
    for i in range(1, len(funnel)):
        prev = funnel.iloc[i - 1]
        curr = funnel.iloc[i]
        entering = int(prev["users"])
        progressed = int(curr["users"])
        lost = max(entering - progressed, 0)
        conv_rate = (progressed / entering) if entering > 0 else 0.0
        drop_rate = (lost / entering) if entering > 0 else 0.0
        rows.append(
            {
                "stage_num": i + 1,
                "transition": f"{prev['stage_label']} -> {curr['stage_label']}",
                "to_label": str(curr["stage_label"]),
                "entering_users": entering,
                "progressed_users": progressed,
                "abandoned_users": lost,
                "stage_conversion_rate": conv_rate,
                "abandonment_rate": drop_rate,
            }
        )
    df = pd.DataFrame(rows)
    df["is_max_drop"] = df["abandoned_users"] == df["abandoned_users"].max()
    return df


def render_overview_page(
    funnel: pd.DataFrame,
    transitions: pd.DataFrame,
    daily_trends: pd.DataFrame,
    segment: pd.DataFrame,
    manifest: dict,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Overview</div>
            <p class="rl-subtitle">Understand customer behavior and uncover conversion opportunities.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    f1, f2, f3, f4 = st.columns([1.2, 1.3, 1.3, 1.2])
    with f1:
        st.caption("Dataset")
        st.markdown("**Retailrocket Dataset**")
    with f2:
        st.caption("Date range")
        start_d = str(manifest.get("date_range_start_utc", "All events"))[:10]
        end_d = str(manifest.get("date_range_end_utc", ""))[:10]
        date_label = f"{start_d} to {end_d}" if end_d else "All events"
        st.selectbox("Date range", [date_label], label_visibility="collapsed")
    with f3:
        st.caption("User scope")
        st.selectbox("User scope", ["All eligible users (<= 7d)"], label_visibility="collapsed")
    with f4:
        st.caption("Export")
        csv_bytes = funnel.to_csv(index=False).encode("utf-8") if not funnel.empty else b""
        st.download_button(
            "Export Funnel CSV",
            data=csv_bytes,
            file_name="retaillytics_funnel_summary.csv",
            mime="text/csv",
            use_container_width=True,
        )

    st.markdown("<div style='height: 0.85rem;'></div>", unsafe_allow_html=True)

    stage_map = funnel.set_index("stage") if not funnel.empty and "stage" in funnel.columns else pd.DataFrame()
    viewers = int(stage_map.loc["product_view", "users"]) if "product_view" in stage_map.index else 0
    cart_users = int(stage_map.loc["cart", "users"]) if "cart" in stage_map.index else 0
    buyers = int(stage_map.loc["purchase", "users"]) if "purchase" in stage_map.index else 0
    total_visitors = int(manifest.get("unique_visitors", viewers))
    total_tx = int(manifest.get("total_transactions", buyers))
    overall_rate = (buyers / viewers) if viewers > 0 else 0.0
    atc_rate = (cart_users / viewers) if viewers > 0 else 0.0

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        kpi_card(
            "Overall Conversion Rate",
            f"{overall_rate:.2%}",
            "Product View -> Transaction",
            "Share of product viewers who complete a chronological transaction within 7 days.",
            value_color=PALETTE["teal"],
        )
    with c2:
        kpi_card(
            "Total Unique Visitors",
            f"{total_visitors:,}",
            f"{viewers:,} product viewers",
            "Distinct visitors recorded across chronological funnel stages.",
        )
    with c3:
        kpi_card(
            "Total Transactions",
            f"{total_tx:,}",
            f"{buyers:,} unique buyers",
            "Completed purchase events in source logs (unit count indicators; no currency values).",
        )
    with c4:
        kpi_card(
            "Add-to-Cart Progression",
            f"{atc_rate:.2%}",
            f"{cart_users:,} cart users",
            "Share of product viewers who add at least one item to cart.",
            value_color=PALETTE["blue"],
        )

    st.markdown("<div style='height: 1.15rem;'></div>", unsafe_allow_html=True)

    left_col, right_col = st.columns([1.05, 1.15])
    with left_col:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Conversion Funnel</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Journey progression across sequential stages</div>', unsafe_allow_html=True)

        if not funnel.empty:
            funnel_fig = go.Figure(
                go.Funnel(
                    y=funnel["stage_label"],
                    x=funnel["users"],
                    textinfo="value+percent initial",
                    marker=dict(color=[PALETTE["navy"], PALETTE["blue"], PALETTE["teal"]][: len(funnel)]),
                )
            )
            style_chart(funnel_fig, height=310)
            st.plotly_chart(funnel_fig, use_container_width=True)
        else:
            st.info("Funnel summary data is not yet generated.")
        st.markdown("</div>", unsafe_allow_html=True)

    with right_col:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Conversion Trend</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Daily purchase conversion and 7-day rolling context</div>', unsafe_allow_html=True)

        if not daily_trends.empty and "period_start" in daily_trends.columns:
            tdf = daily_trends.copy()
            tdf["dt"] = pd.to_datetime(tdf["period_start"], utc=True, errors="coerce")
            rate_col = (
                "overall_conversion_rate"
                if "overall_conversion_rate" in tdf.columns
                else tdf.select_dtypes("number").columns[0]
            )
            tdf["rolling_7d"] = tdf[rate_col].rolling(7, min_periods=1).mean()

            trend_fig = go.Figure()
            trend_fig.add_trace(
                go.Scatter(
                    x=tdf["dt"],
                    y=tdf[rate_col],
                    name="Daily conversion",
                    mode="lines",
                    line=dict(color=PALETTE["teal"], width=2.2),
                )
            )
            trend_fig.add_trace(
                go.Scatter(
                    x=tdf["dt"],
                    y=tdf["rolling_7d"],
                    name="7-day average",
                    mode="lines",
                    line=dict(color=PALETTE["navy"], width=1.6, dash="dot"),
                )
            )
            trend_fig.update_yaxes(tickformat=".2%")
            style_chart(trend_fig, height=310)
            st.plotly_chart(trend_fig, use_container_width=True)
        else:
            st.info("Daily trend data is not yet available.")
        st.markdown("</div>", unsafe_allow_html=True)

    if not transitions.empty:
        worst = transitions.loc[transitions["abandonment_rate"].idxmax()]
        st.markdown(
            f"""
            <div class="insight-box">
                <div class="section-title" style="color: {PALETTE["coral"]};">Conversion Opportunity</div>
                <div style="font-size: 0.9rem; color: {PALETTE["navy"]}; margin-top: 0.25rem;">
                    The largest relative drop-off occurs between <strong>{worst["transition"]}</strong>
                    (<strong>{worst["abandonment_rate"]:.1%}</strong> drop-off,
                    <strong>{int(worst["abandoned_users"]):,}</strong> users lost).
                    Investigate product relevance, pricing clarity, and product-page usability before prioritizing
                    downstream checkout changes.
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if not segment.empty:
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Available Segment Breakdown</div>', unsafe_allow_html=True)
        st.markdown(
            '<div class="section-caption">Client device, traffic channel, and campaign attributes are unavailable in Retailrocket logs</div>',
            unsafe_allow_html=True,
        )
        st.dataframe(segment.head(12), use_container_width=True, hide_index=True)
        st.markdown("</div>", unsafe_allow_html=True)


def render_conversion_funnel_page(
    funnel: pd.DataFrame,
    transitions: pd.DataFrame,
    daily_trends: pd.DataFrame,
) -> None:
    st.markdown(
        """
        <div class="rl-header">
            <div class="rl-title">Conversion Funnel</div>
            <p class="rl-subtitle">Analyze how visitors progress from discovery to purchase.</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2, c3 = st.columns([1.4, 1.2, 1.4])
    with c1:
        view_mode = st.selectbox(
            "Funnel metric lens",
            [
                "Overall conversion",
                "Stage-to-stage conversion",
                "Relative abandonment",
                "Absolute user losses",
            ],
        )
    with c2:
        st.selectbox("Conversion window", ["7 days (168h)", "All chronological"])
    with c3:
        st.selectbox("Counting method", ["Unique users (deduplicated)"])

    st.markdown("<div style='height: 0.9rem;'></div>", unsafe_allow_html=True)

    if not funnel.empty:
        stage_cols = st.columns(len(funnel))
        for idx, (_, row) in enumerate(funnel.iterrows()):
            with stage_cols[idx]:
                users_val = int(row["users"])
                overall_val = float(row.get("overall_conversion_rate", 0.0))
                step_val = float(row.get("step_conversion_rate", 0.0))
                drop_val = float(row.get("drop_off_rate", 0.0))
                if idx == 0:
                    sub_line = "100.0% eligible visitors"
                else:
                    sub_line = f"{step_val:.1%} stage conv. | {drop_val:.1%} drop-off"
                kpi_card(
                    f"STAGE {idx + 1} - {str(row['stage_label']).upper()}",
                    f"{users_val:,}",
                    f"{sub_line} ({overall_val:.1%} overall)",
                    "Chronological funnel stage count and step progression.",
                    value_color=[PALETTE["navy"], PALETTE["blue"], PALETTE["teal"]][idx % 3],
                )

    st.markdown("<div style='height: 1.1rem;'></div>", unsafe_allow_html=True)

    left, right = st.columns([1.2, 1.0])
    with left:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Sequential Funnel & Stage Comparison</div>', unsafe_allow_html=True)
        st.markdown(f'<div class="section-caption">Active lens: {view_mode}</div>', unsafe_allow_html=True)

        if view_mode == "Overall conversion" and not funnel.empty:
            fig = go.Figure(
                go.Funnel(
                    y=funnel["stage_label"],
                    x=funnel["users"],
                    textinfo="value+percent initial",
                    marker=dict(color=[PALETTE["navy"], PALETTE["blue"], PALETTE["teal"]][: len(funnel)]),
                )
            )
            style_chart(fig, height=320)
            st.plotly_chart(fig, use_container_width=True)
        elif not transitions.empty:
            metric_map = {
                "Stage-to-stage conversion": ("stage_conversion_rate", PALETTE["teal"], ".1%"),
                "Relative abandonment": ("abandonment_rate", PALETTE["coral"], ".1%"),
                "Absolute user losses": ("abandoned_users", PALETTE["coral"], ","),
            }
            col_key, bar_color, fmt = metric_map.get(
                view_mode, ("stage_conversion_rate", PALETTE["teal"], ".1%")
            )
            bar_fig = go.Figure(
                go.Bar(
                    y=transitions["transition"],
                    x=transitions[col_key],
                    orientation="h",
                    marker_color=bar_color,
                    text=[
                        f"{v:.1%}" if fmt == ".1%" else f"{int(v):,}"
                        for v in transitions[col_key]
                    ],
                    textposition="outside",
                )
            )
            bar_fig.update_yaxes(autorange="reversed")
            if fmt == ".1%":
                bar_fig.update_xaxes(tickformat=".0%")
            style_chart(bar_fig, height=320)
            st.plotly_chart(bar_fig, use_container_width=True)

        st.markdown("</div>", unsafe_allow_html=True)

    with right:
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Stage Transition Breakdown</div>', unsafe_allow_html=True)
        st.markdown('<div class="section-caption">Entering, progressed, and lost users per step</div>', unsafe_allow_html=True)
        if not transitions.empty:
            disp = transitions[
                [
                    "transition",
                    "entering_users",
                    "progressed_users",
                    "abandoned_users",
                    "stage_conversion_rate",
                    "abandonment_rate",
                ]
            ].rename(
                columns={
                    "transition": "Transition",
                    "entering_users": "Entering",
                    "progressed_users": "Progressed",
                    "abandoned_users": "Lost",
                    "stage_conversion_rate": "Stage Conv.",
                    "abandonment_rate": "Drop-Off",
                }
            )
            st.dataframe(
                disp.style.format(
                    {
                        "Entering": "{:,}",
                        "Progressed": "{:,}",
                        "Lost": "{:,}",
                        "Stage Conv.": "{:.2%}",
                        "Drop-Off": "{:.2%}",
                    }
                ),
                use_container_width=True,
                hide_index=True,
            )
        st.markdown("</div>", unsafe_allow_html=True)

    if not daily_trends.empty and "period_start" in daily_trends.columns:
        st.markdown("<div style='height: 1rem;'></div>", unsafe_allow_html=True)
        st.markdown('<div class="rl-card">', unsafe_allow_html=True)
        st.markdown('<div class="section-title">Conversion Trend Over Time</div>', unsafe_allow_html=True)
        tdf = daily_trends.copy()
        tdf["dt"] = pd.to_datetime(tdf["period_start"], utc=True, errors="coerce")
        fig = go.Figure()
        if "view_to_cart_rate" in tdf.columns:
            fig.add_trace(
                go.Scatter(
                    x=tdf["dt"],
                    y=tdf["view_to_cart_rate"],
                    name="View -> Cart",
                    line=dict(color=PALETTE["blue"], width=2),
                )
            )
        if "overall_conversion_rate" in tdf.columns:
            fig.add_trace(
                go.Scatter(
                    x=tdf["dt"],
                    y=tdf["overall_conversion_rate"],
                    name="Overall Purchase",
                    line=dict(color=PALETTE["teal"], width=2.2),
                )
            )
        fig.update_yaxes(tickformat=".2%")
        style_chart(fig, height=280)
        st.plotly_chart(fig, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)


def main() -> None:
    st.set_page_config(
        page_title="Retaillytics | E-Commerce Intelligence",
        page_icon="📊",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_retaillytics_css()

    funnel = load_csv_cached("funnel_summary.csv", file_mtime("funnel_summary.csv"))
    if not funnel.empty and "stage_label" not in funnel.columns:
        funnel["stage_label"] = (
            funnel["stage"]
            .map({"product_view": "Product View", "cart": "Add to Cart", "purchase": "Transaction"})
            .fillna(funnel["stage"])
        )

    transitions = build_stage_transitions(funnel)
    daily_trends = load_csv_cached("daily_trends.csv", file_mtime("daily_trends.csv"))
    segment = load_csv_cached("segment_summary.csv", file_mtime("segment_summary.csv"))
    item_perf = load_csv_cached("item_performance.csv", file_mtime("item_performance.csv"))
    latency_summary = load_csv_cached("purchase_latency_summary.csv", file_mtime("purchase_latency_summary.csv"))
    heatmap = load_csv_cached("activity_heatmap.csv", file_mtime("activity_heatmap.csv"))
    experiments = load_csv_cached("experiment_opportunities.csv", file_mtime("experiment_opportunities.csv"))
    quality_df = load_csv_cached("data_quality_summary.csv", file_mtime("data_quality_summary.csv"))
    repeat_buyer_df = load_csv_cached("repeat_buyer_summary.csv", file_mtime("repeat_buyer_summary.csv"))

    manifest_path = REPORTS_PATH / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}

    with st.sidebar:
        st.markdown(
            """
            <div class="brand-box">
                <div class="brand-name">Retaillytics</div>
                <div class="brand-sub">E-commerce Intelligence</div>
                <div class="live-pill">Live analytics</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        st.session_state.setdefault("active_page", "Overview")
        st.session_state.setdefault("_last_ws", WORKSPACE_PAGES[0])
        st.session_state.setdefault("_last_sys", SYSTEM_PAGES[0])

        st.markdown('<div class="nav-group-label">Workspace</div>', unsafe_allow_html=True)
        ws_choice = st.radio(
            "Workspace navigation",
            WORKSPACE_PAGES,
            index=WORKSPACE_PAGES.index(st.session_state["_last_ws"]),
            label_visibility="collapsed",
        )

        st.markdown('<div class="nav-group-label">System</div>', unsafe_allow_html=True)
        sys_choice = st.radio(
            "System navigation",
            SYSTEM_PAGES,
            index=SYSTEM_PAGES.index(st.session_state["_last_sys"]),
            label_visibility="collapsed",
        )

        if ws_choice != st.session_state["_last_ws"]:
            st.session_state["_last_ws"] = ws_choice
            st.session_state["active_page"] = ws_choice
        elif sys_choice != st.session_state["_last_sys"]:
            st.session_state["_last_sys"] = sys_choice
            st.session_state["active_page"] = sys_choice

        active_page = st.session_state["active_page"]

        st.markdown(
            f"""
            <div class="sidebar-footer">
                <div><strong>Dataset:</strong> Retailrocket</div>
                <div><strong>Window:</strong> &lt;= 7d chronological</div>
                <div><strong>Version:</strong> v1.0 (UI Redesign)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if active_page == "Overview":
        render_overview_page(funnel, transitions, daily_trends, segment, manifest)
    elif active_page == "Conversion Funnel":
        render_conversion_funnel_page(funnel, transitions, daily_trends)
    elif active_page == "Customer Journeys":
        render_customer_journeys_page(funnel, latency_summary, PALETTE, style_chart, kpi_card)
    elif active_page == "Audience & Cohorts":
        render_audience_cohorts_page(repeat_buyer_df, PALETTE, style_chart)
    elif active_page == "Product Analytics":
        render_product_analytics_page(item_perf, PALETTE, style_chart, kpi_card)
    elif active_page == "Behavioral Trends":
        render_behavioral_trends_page(heatmap, daily_trends, latency_summary, PALETTE, style_chart)
    elif active_page == "Experiment Lab":
        render_experiment_lab_page(experiments, transitions, PALETTE, style_chart)
    elif active_page == "Data Quality":
        render_data_quality_page(quality_df, repeat_buyer_df, manifest, kpi_card, PALETTE)
    else:
        render_settings_page(manifest, REPORTS_PATH)


if __name__ == "__main__":
    main()