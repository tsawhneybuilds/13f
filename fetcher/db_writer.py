"""
Writes fetched filing metadata and holdings into SQLite.
All writes are idempotent — existing rows are skipped.
"""
import sqlite3
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def insert_filing(
    conn: sqlite3.Connection,
    accession_number: str,
    cik: str,
    period_of_report: str,
    filing_date: str,
) -> bool:
    """
    Insert a filing stub row. Returns True if inserted, False if already existed.
    total_value_thousands and num_holdings are set later by update_filing_totals.
    """
    existing = conn.execute(
        "SELECT 1 FROM filings WHERE accession_number = ? LIMIT 1",
        (accession_number,),
    ).fetchone()
    if existing:
        return False

    conn.execute(
        """
        INSERT INTO filings
            (accession_number, cik, period_of_report, filing_date, fetched_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (accession_number, cik, period_of_report, filing_date, _now_iso()),
    )
    return True


def insert_holdings(
    conn: sqlite3.Connection,
    accession_number: str,
    cik: str,
    period_of_report: str,
    records: list[dict],
) -> int:
    """
    Insert holdings for a filing in a single transaction.
    Returns the number of rows inserted.
    """
    rows = [
        (
            accession_number,
            cik,
            period_of_report,
            r.get("name_of_issuer"),
            r.get("title_of_class"),
            r.get("cusip"),
            r.get("value_thousands"),
            r.get("shares_or_prn_amt"),
            r.get("sh_prn_type"),
            r.get("put_call"),
        )
        for r in records
    ]
    conn.executemany(
        """
        INSERT INTO holdings
            (accession_number, cik, period_of_report, name_of_issuer,
             title_of_class, cusip, value_thousands, shares_or_prn_amt,
             sh_prn_type, put_call)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )
    return len(rows)


def update_filing_totals(
    conn: sqlite3.Connection,
    accession_number: str,
    total_value_thousands: int,
    num_holdings: int,
) -> None:
    conn.execute(
        """
        UPDATE filings
        SET total_value_thousands = ?, num_holdings = ?, fetched_at = ?
        WHERE accession_number = ?
        """,
        (total_value_thousands, num_holdings, _now_iso(), accession_number),
    )


def write_filing_with_holdings(
    conn: sqlite3.Connection,
    accession_number: str,
    cik: str,
    period_of_report: str,
    filing_date: str,
    holdings: list[dict],
) -> dict:
    """
    Atomic write: insert filing + holdings + update totals, all in one transaction.
    Returns a summary dict.
    """
    from db.queries import holdings_exist_for_filing

    with conn:
        # Insert filing stub if new
        is_new_filing = insert_filing(conn, accession_number, cik, period_of_report, filing_date)

        # Skip if holdings already loaded
        if holdings_exist_for_filing(conn, accession_number):
            return {"accession_number": accession_number, "skipped": True, "num_holdings": 0}

        # Insert holdings
        num = insert_holdings(conn, accession_number, cik, period_of_report, holdings)

        # Compute totals
        total_value = sum(
            r.get("value_thousands") or 0
            for r in holdings
            if r.get("value_thousands") is not None
        )

        update_filing_totals(conn, accession_number, total_value, num)

    return {
        "accession_number": accession_number,
        "skipped": False,
        "num_holdings": num,
        "total_value_thousands": total_value,
        "is_new_filing": is_new_filing,
    }
