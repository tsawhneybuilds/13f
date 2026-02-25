"""
Streamlit entry point for the 13F Holdings Viewer.

Run with:
    streamlit run app/main.py
"""
import sys
import os

# Ensure project root is on path regardless of where streamlit is launched from
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

import streamlit as st
from db.schema import DB_PATH, init_db, get_connection
from db.queries import get_all_funds
from app.sidebar import render_sidebar
from app.filings_view import render_filings_view
from app.charts import render_chart

st.set_page_config(
    page_title="13F Holdings Viewer",
    page_icon="📊",
    layout="wide",
)


@st.cache_resource
def _get_conn():
    """Single shared read connection (WAL mode allows concurrent reads)."""
    if not os.path.exists(DB_PATH):
        return None
    return get_connection(DB_PATH)


def main() -> None:
    # Check if DB exists; offer to init if not
    db_exists = os.path.exists(DB_PATH)

    if not db_exists:
        st.title("13F Holdings Viewer")
        st.info(
            "Database not found. Initialize it by running:\n\n"
            "```bash\npython scripts/seed.py\n```\n\n"
            "This will fetch all 13F filings for Bridgewater, Discovery Capital, "
            "and Tudor Investment Corp (~5–10 minutes)."
        )
        if st.button("Initialize empty database"):
            init_db()
            st.success("Database created. Run `python scripts/seed.py` to populate it.")
            st.rerun()
        return

    # Use a fresh connection per request for the sidebar (which may write)
    write_conn = get_connection(DB_PATH)

    try:
        selected_fund = render_sidebar(write_conn)
    finally:
        write_conn.close()

    if not selected_fund:
        st.info("Run `python scripts/seed.py` to load data, then refresh the page.")
        return

    # Read-only connection for the main panel
    read_conn = get_connection(DB_PATH)
    try:
        all_funds = get_all_funds(read_conn)
        render_chart(read_conn, selected_fund, all_funds, DB_PATH)
        st.markdown("---")
        render_filings_view(read_conn, selected_fund, DB_PATH)
    finally:
        read_conn.close()


if __name__ == "__main__":
    main()
