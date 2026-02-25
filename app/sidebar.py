"""
Sidebar: fund selector, refresh button, last-updated timestamp,
Manage Funds form, and Seed Data runner.
"""
import os
import sys
import subprocess
import streamlit as st
import sqlite3
from db.queries import get_all_funds, get_latest_fetched_at

project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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
        _render_manage_funds(conn)
        _render_seed_data(funds)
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

    _render_manage_funds(conn)
    _render_seed_data(funds)

    return selected_fund


def _render_manage_funds(conn: sqlite3.Connection) -> None:
    with st.sidebar.expander("Manage Funds"):
        cik_input = st.text_input("CIK (10-digit)", key="add_fund_cik")
        name_input = st.text_input("Display name", key="add_fund_name")

        if st.button("Add Fund", key="add_fund_btn"):
            if not cik_input or not name_input:
                st.error("Both CIK and display name are required.")
            else:
                ok, message = add_fund_to_db(conn, cik_input.strip(), name_input.strip())
                if ok:
                    st.success(message)
                    st.rerun()
                else:
                    st.error(message)


def add_fund_to_db(conn: sqlite3.Connection, cik: str, short_name: str) -> tuple[bool, str]:
    """
    Validate and insert a new fund into the funds table.
    Returns (ok, message).
    """
    # Zero-pad to 10 digits and validate
    cik = cik.zfill(10)
    if not cik.isdigit() or len(cik) != 10:
        return False, f"CIK must be a numeric string (got '{cik}')."

    # Check for duplicate
    existing = conn.execute(
        "SELECT cik FROM funds WHERE cik = ?", (cik,)
    ).fetchone()
    if existing:
        return False, f"Fund with CIK {cik} is already in the database."

    try:
        conn.execute(
            "INSERT INTO funds(cik, name, short_name) VALUES (?, ?, ?)",
            (cik, short_name, short_name),
        )
        conn.commit()
        return True, f"Fund '{short_name}' (CIK: {cik}) added successfully."
    except Exception as e:
        return False, f"Failed to insert fund: {e}"


def _render_seed_data(funds: list[dict]) -> None:
    with st.sidebar.expander("Seed Data"):
        fund_options = {"All Funds": "all"}
        for f in funds:
            fund_options[f["short_name"]] = f["cik"]

        selected_label = st.selectbox(
            "Fund to seed", list(fund_options.keys()), key="seed_fund_select"
        )
        selected_cik = fund_options[selected_label]

        limit = st.number_input(
            "Limit filings (0 = all)", min_value=0, value=0, step=1,
            key="seed_limit",
        )

        if st.button("Run Seed", key="seed_run_btn"):
            _run_seed(selected_cik, int(limit))


def _run_seed(selected_cik: str, limit: int) -> None:
    cmd = [sys.executable, "scripts/seed.py"]
    if selected_cik != "all":
        cmd += ["--cik", selected_cik]
    if limit > 0:
        cmd += ["--limit", str(limit)]

    output_placeholder = st.empty()
    buffer_lines: list[str] = []

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            cwd=project_root,
        )

        for line in proc.stdout:
            buffer_lines.append(line.rstrip())
            # Cap display at last 200 lines
            display = "\n".join(buffer_lines[-200:])
            output_placeholder.code(display, language=None)

        proc.wait()

        if proc.returncode == 0:
            st.success("Seed completed successfully.")
        else:
            st.error(f"Seed exited with code {proc.returncode}.")

    except Exception as e:
        st.error(f"Failed to run seed: {e}")
        return

    st.cache_data.clear()
    st.rerun()


def _refresh_fund(conn: sqlite3.Connection, fund: dict) -> None:
    """Fetch any new filings for the selected fund and write them to DB."""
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
