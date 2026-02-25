"""
Filings view: list of quarterly 13F filings with expandable holdings tables.
"""
import sqlite3
import streamlit as st
import pandas as pd
from db.queries import get_filings_for_fund, get_holdings_for_filing


@st.cache_data(ttl=300)
def _cached_holdings(accession_number: str, db_path: str) -> list[dict]:
    """Cache holdings per accession number for 5 minutes."""
    import sqlite3 as _sqlite3
    conn = _sqlite3.connect(db_path)
    conn.row_factory = _sqlite3.Row
    holdings = get_holdings_for_filing(conn, accession_number)
    conn.close()
    return holdings


def _format_value(val_thousands: int | None) -> str:
    if val_thousands is None:
        return "—"
    billions = val_thousands / 1_000_000_000
    if billions >= 1:
        return f"${billions:.2f}B"
    millions = val_thousands / 1_000_000
    return f"${millions:.1f}M"


def _quarter_label(period: str) -> str:
    """Convert '2024-09-30' → 'Q3 2024'."""
    try:
        from datetime import date
        d = date.fromisoformat(period)
        q = (d.month - 1) // 3 + 1
        return f"Q{q} {d.year}"
    except Exception:
        return period


def render_filings_view(conn: sqlite3.Connection, fund: dict, db_path: str) -> None:
    if not fund:
        return

    cik = fund["cik"]
    short_name = fund["short_name"]

    st.header(f"{short_name} — 13F Filings")

    filings = get_filings_for_fund(conn, cik)

    if not filings:
        st.info(
            "No filings in database yet. Run `python scripts/seed.py` to populate data, "
            "or click **Refresh Data** in the sidebar."
        )
        return

    for filing in filings:
        acc = filing["accession_number"]
        period = filing["period_of_report"]
        filing_date = filing["filing_date"]
        total_val = filing["total_value_thousands"]
        num_h = filing["num_holdings"]

        quarter = _quarter_label(period)
        total_str = _format_value(total_val)
        label = f"{quarter}  |  Filed: {filing_date}  |  {num_h or '—'} holdings  |  {total_str}"

        with st.expander(label):
            holdings = _cached_holdings(acc, db_path)

            if not holdings:
                st.info("No holdings data for this filing.")
                continue

            # Build display DataFrame
            total_value = sum(h["value_thousands"] or 0 for h in holdings)
            rows = []
            for rank, h in enumerate(holdings, 1):
                val = h["value_thousands"] or 0
                pct = (val / total_value * 100) if total_value else 0
                put_call = h.get("put_call") or ""
                type_label = h.get("sh_prn_type") or ""
                if put_call:
                    type_label = f"{type_label} ({put_call})"

                rows.append({
                    "Rank": rank,
                    "Issuer": h["name_of_issuer"] or "—",
                    "CUSIP": h["cusip"] or "—",
                    "Value ($M)": round(val / 1_000_000, 2),
                    "Shares": h["shares_or_prn_amt"],
                    "Type": type_label,
                    "% Portfolio": round(pct, 2),
                })

            df = pd.DataFrame(rows)

            st.dataframe(
                df,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Rank": st.column_config.NumberColumn(width="small"),
                    "Value ($M)": st.column_config.NumberColumn(format="$%.2f M"),
                    "% Portfolio": st.column_config.NumberColumn(format="%.2f%%"),
                    "Shares": st.column_config.NumberColumn(format="%,.0f"),
                },
            )
