"""
Sidebar: fund selector, refresh button, and last-updated timestamp.
"""
import streamlit as st
import sqlite3
from db.queries import get_all_funds, get_latest_fetched_at


def render_sidebar(conn: sqlite3.Connection) -> dict:
    """
    Render the sidebar and return the currently selected fund dict.
    Triggers a live fetch if the user clicks 'Refresh Data'.
    """
    st.sidebar.title("13F Holdings Viewer")
    st.sidebar.markdown("---")

    funds = get_all_funds(conn)
    if not funds:
        st.sidebar.error("No funds in database. Run `python scripts/seed.py` first.")
        return {}

    fund_names = [f["short_name"] for f in funds]
    selected_name = st.sidebar.selectbox("Select Fund", fund_names)
    selected_fund = next(f for f in funds if f["short_name"] == selected_name)

    # Last updated timestamp
    latest = get_latest_fetched_at(conn, selected_fund["cik"])
    if latest:
        st.sidebar.caption(f"Last updated: {latest[:10]}")
    else:
        st.sidebar.caption("No data yet — run seed.py")

    st.sidebar.markdown("---")

    # Refresh button — triggers live fetch for this fund
    if st.sidebar.button("Refresh Data", use_container_width=True):
        _refresh_fund(conn, selected_fund)

    st.sidebar.markdown("---")
    st.sidebar.markdown(
        "**How to seed all data:**\n"
        "```\npython scripts/seed.py\n```"
    )

    return selected_fund


def _refresh_fund(conn: sqlite3.Connection, fund: dict) -> None:
    """Fetch any new filings for the selected fund and write them to DB."""
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

    from fetcher.edgar_client import fetch_filings_metadata, fetch_holdings
    from fetcher.db_writer import write_filing_with_holdings
    from db.queries import holdings_exist_for_filing

    cik = fund["cik"]
    short_name = fund["short_name"]

    with st.sidebar:
        with st.spinner(f"Fetching new filings for {short_name}…"):
            try:
                metadata = fetch_filings_metadata(cik)
            except Exception as e:
                st.error(f"Failed to fetch metadata: {e}")
                return

        new_filings = [m for m in metadata if not holdings_exist_for_filing(conn, m["accession_number"])]

        if not new_filings:
            st.success("Already up to date!")
            return

        progress = st.progress(0, text=f"Fetching {len(new_filings)} new filing(s)…")
        errors = 0

        for i, fm in enumerate(new_filings, 1):
            try:
                holdings = fetch_holdings(fm["accession_number"], cik)
                if holdings:
                    write_filing_with_holdings(
                        conn=conn,
                        accession_number=fm["accession_number"],
                        cik=cik,
                        period_of_report=fm["period_of_report"],
                        filing_date=fm["filing_date"],
                        holdings=holdings,
                    )
            except Exception as e:
                errors += 1
            progress.progress(i / len(new_filings), text=f"Processed {i}/{len(new_filings)}")

        if errors:
            st.warning(f"Completed with {errors} error(s). Check logs.")
        else:
            st.success(f"Loaded {len(new_filings)} new filing(s)!")
        st.rerun()
