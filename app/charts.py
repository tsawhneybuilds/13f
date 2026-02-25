"""
Charts: top holdings over time as an interactive Plotly time-series.
Supports three modes: Single Fund, All Funds, Selected Funds.
"""
import sqlite3
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from db.queries import get_top_holdings_timeseries_with_pct, get_top_holdings_multi_fund


@st.cache_data(ttl=300)
def _cached_timeseries_with_pct(cik: str, top_n: int, db_path: str) -> list[dict]:
    import sqlite3 as _sqlite3
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    rows = get_top_holdings_timeseries_with_pct(conn, cik, top_n)
    conn.close()
    return rows


@st.cache_data(ttl=300)
def _cached_multi_fund(ciks: tuple, top_n: int, db_path: str) -> list[dict]:
    import sqlite3 as _sqlite3
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    rows = get_top_holdings_multi_fund(conn, list(ciks), top_n)
    conn.close()
    return rows


def _best_name_for_cusip(group: pd.DataFrame) -> str:
    """Return the most recently used issuer name for a CUSIP."""
    latest = group.sort_values("period_of_report", ascending=False).iloc[0]
    return latest["name_of_issuer"]


def _period_label(dt: pd.Timestamp) -> str:
    q = (dt.month - 1) // 3 + 1
    return f"Q{q} {dt.year}"


def _apply_period_filter(df: pd.DataFrame, key: str) -> pd.DataFrame:
    """Show a quarter range slider and return the time-filtered DataFrame."""
    periods = sorted(df["period_of_report"].unique())
    if len(periods) < 2:
        return df
    labels = [_period_label(p) for p in periods]
    label_to_period = dict(zip(labels, periods))
    selected = st.select_slider(
        "Time period",
        options=labels,
        value=(labels[0], labels[-1]),
        key=key,
    )
    start = label_to_period[selected[0]]
    end = label_to_period[selected[1]]
    return df[(df["period_of_report"] >= start) & (df["period_of_report"] <= end)]


def _apply_common_layout(fig: go.Figure, title: str, y_label: str) -> None:
    fig.update_layout(
        title=title,
        xaxis_title="Quarter",
        yaxis_title=y_label,
        hovermode="x unified",
        legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
        margin=dict(r=200),
        height=520,
        template="plotly_white",
    )


def render_chart(
    conn: sqlite3.Connection,
    selected_fund: dict,
    all_funds: list[dict],
    db_path: str,
) -> None:
    if not selected_fund:
        return

    st.subheader("Top Holdings Over Time")

    # --- Mode selector ---
    mode = st.radio(
        "Chart mode",
        ["Single Fund", "All Funds", "Selected Funds"],
        horizontal=True,
        key="chart_mode",
    )

    # --- Controls row ---
    col1, col2, col3 = st.columns([2, 2, 3])

    with col1:
        top_n = st.slider(
            "Top holdings", min_value=3, max_value=20, value=10, step=1,
            key="chart_top_n",
        )

    with col2:
        pct_disabled = mode != "Single Fund"
        metric = st.radio(
            "Metric",
            ["Value ($B)", "% of Portfolio"],
            key="chart_metric",
            disabled=pct_disabled,
        )

    with col3:
        if mode == "Selected Funds":
            fund_options = {f["short_name"]: f["cik"] for f in all_funds}
            selected_names = st.multiselect(
                "Funds to include",
                options=list(fund_options.keys()),
                default=list(fund_options.keys()),
                key="chart_selected_funds",
            )
            selected_ciks = [fund_options[n] for n in selected_names]
        else:
            selected_ciks = []

    # --- Render based on mode ---
    if mode == "Single Fund":
        _render_single_fund(selected_fund, top_n, metric, db_path)
    elif mode == "All Funds":
        _render_multi_fund(all_funds, top_n, db_path, label="All Funds")
    else:
        if len(selected_ciks) < 2:
            st.warning("Select at least 2 funds to use Selected Funds mode.")
            return
        funds_subset = [f for f in all_funds if f["cik"] in selected_ciks]
        _render_multi_fund(funds_subset, top_n, db_path, label="Selected Funds")


def _render_single_fund(fund: dict, top_n: int, metric: str, db_path: str) -> None:
    cik = fund["cik"]
    short_name = fund["short_name"]

    rows = _cached_timeseries_with_pct(cik, top_n, db_path)
    if not rows:
        st.info("No time-series data available. Run seed.py to populate.")
        return

    df = pd.DataFrame(rows)
    df["period_of_report"] = pd.to_datetime(df["period_of_report"])
    df["value_billions"] = df["value_thousands"] / 1_000_000_000
    df["pct_portfolio"] = df["pct_portfolio"].fillna(0)

    df = _apply_period_filter(df, key=f"period_filter_{cik}")

    if df.empty:
        st.info("No data in the selected time range.")
        return

    cusip_names = (
        df.groupby("cusip")
        .apply(_best_name_for_cusip, include_groups=False)
        .to_dict()
    )

    top_cusips = (
        df.sort_values(["period_of_report", "value_thousands"], ascending=[True, False])
        .groupby("period_of_report")
        .head(top_n)["cusip"]
        .unique()
        .tolist()
    )

    use_pct = metric == "% of Portfolio"
    y_col = "pct_portfolio" if use_pct else "value_billions"
    y_label = "% of Portfolio" if use_pct else "Portfolio Value ($B)"
    hover_fmt = "%{y:.1f}%" if use_pct else "$%{y:.2f}B"

    fig = go.Figure()
    for cusip in top_cusips:
        subset = df[df["cusip"] == cusip].sort_values("period_of_report")
        display_name = cusip_names.get(cusip, cusip)
        fig.add_trace(
            go.Scatter(
                x=subset["period_of_report"],
                y=subset[y_col],
                mode="lines+markers",
                name=display_name,
                hovertemplate=(
                    f"<b>{display_name}</b><br>"
                    "Quarter: %{x|%b %Y}<br>"
                    f"Value: {hover_fmt}<extra></extra>"
                ),
            )
        )

    _apply_common_layout(fig, f"{short_name} — Top {top_n} Holdings", y_label)
    st.plotly_chart(fig, use_container_width=True)


def _render_multi_fund(
    funds: list[dict], top_n: int, db_path: str, label: str
) -> None:
    if not funds:
        st.warning("No funds available.")
        return

    ciks = tuple(sorted(f["cik"] for f in funds))
    rows = _cached_multi_fund(ciks, top_n, db_path)

    if not rows:
        st.info("No time-series data available for the selected funds.")
        return

    df = pd.DataFrame(rows)
    df["period_of_report"] = pd.to_datetime(df["period_of_report"])
    df["value_billions"] = df["value_thousands"] / 1_000_000_000

    ciks_key = "_".join(ciks)
    df = _apply_period_filter(df, key=f"period_filter_{ciks_key}")

    if df.empty:
        st.info("No data in the selected time range.")
        return

    cusip_names = (
        df.groupby("cusip")
        .apply(_best_name_for_cusip, include_groups=False)
        .to_dict()
    )

    top_cusips = (
        df.sort_values(["period_of_report", "value_thousands"], ascending=[True, False])
        .groupby("period_of_report")
        .head(top_n)["cusip"]
        .unique()
        .tolist()
    )

    fig = go.Figure()
    for cusip in top_cusips:
        subset = df[df["cusip"] == cusip].sort_values("period_of_report")
        display_name = cusip_names.get(cusip, cusip)
        fig.add_trace(
            go.Scatter(
                x=subset["period_of_report"],
                y=subset["value_billions"],
                mode="lines+markers",
                name=display_name,
                hovertemplate=(
                    f"<b>{display_name}</b><br>"
                    "Quarter: %{x|%b %Y}<br>"
                    "Aggregate Value: $%{y:.2f}B<extra></extra>"
                ),
            )
        )

    fund_names = ", ".join(f["short_name"] for f in funds)
    _apply_common_layout(
        fig,
        f"{label}: Top {top_n} Holdings ({fund_names})",
        "Aggregate Portfolio Value ($B)",
    )
    st.plotly_chart(fig, use_container_width=True)
