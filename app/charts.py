"""
Charts: top holdings over time as an interactive Plotly time-series.
"""
import sqlite3
import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from db.queries import get_top_holdings_timeseries


@st.cache_data(ttl=300)
def _cached_timeseries(cik: str, top_n: int, db_path: str) -> list[dict]:
    import sqlite3 as _sqlite3
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    rows = get_top_holdings_timeseries(conn, cik, top_n)
    conn.close()
    return rows


def _best_name_for_cusip(group: pd.DataFrame) -> str:
    """Return the most recently used issuer name for a CUSIP."""
    latest = group.sort_values("period_of_report", ascending=False).iloc[0]
    return latest["name_of_issuer"]


def render_chart(conn: sqlite3.Connection, fund: dict, db_path: str) -> None:
    if not fund:
        return

    cik = fund["cik"]
    short_name = fund["short_name"]

    st.subheader(f"{short_name} — Top Holdings Over Time")

    top_n = st.slider("Number of top holdings to show", min_value=3, max_value=20,
                      value=10, step=1, key=f"slider_{cik}")

    rows = _cached_timeseries(cik, top_n, db_path)

    if not rows:
        st.info("No time-series data available. Run seed.py to populate.")
        return

    df = pd.DataFrame(rows)
    df["period_of_report"] = pd.to_datetime(df["period_of_report"])
    df["value_billions"] = df["value_thousands"] / 1_000_000

    # Use CUSIP as the stable key; resolve display name from most recent entry
    cusip_names = (
        df.groupby("cusip")
        .apply(_best_name_for_cusip, include_groups=False)
        .to_dict()
    )

    # Determine which CUSIPs appear in any top-N slot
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
                    "Value: $%{y:.2f}B<extra></extra>"
                ),
            )
        )

    fig.update_layout(
        xaxis_title="Quarter",
        yaxis_title="Portfolio Value ($B)",
        hovermode="x unified",
        legend=dict(orientation="v", yanchor="top", y=1, xanchor="left", x=1.02),
        margin=dict(r=200),
        height=520,
        template="plotly_white",
    )

    st.plotly_chart(fig, use_container_width=True)
