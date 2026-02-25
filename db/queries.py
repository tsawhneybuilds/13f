"""
All SQL read queries used by the UI and other modules.
"""
import sqlite3
from typing import Optional


def get_all_funds(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT cik, name, short_name FROM funds ORDER BY short_name"
    ).fetchall()
    return [dict(r) for r in rows]


def get_filings_for_fund(conn: sqlite3.Connection, cik: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT accession_number, period_of_report, filing_date,
               total_value_thousands, num_holdings
        FROM filings
        WHERE cik = ?
        ORDER BY period_of_report DESC
        """,
        (cik,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_holdings_for_filing(conn: sqlite3.Connection, accession_number: str) -> list[dict]:
    rows = conn.execute(
        """
        SELECT name_of_issuer, cusip, title_of_class,
               value_thousands, shares_or_prn_amt, sh_prn_type, put_call
        FROM holdings
        WHERE accession_number = ?
          AND cusip != '000000000'
        ORDER BY value_thousands DESC
        """,
        (accession_number,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_top_holdings_timeseries(
    conn: sqlite3.Connection, cik: str, top_n: int = 10
) -> list[dict]:
    """
    Returns top-N holdings by value per quarter for a given fund.
    Groups by CUSIP to handle issuer name drift. Requires SQLite >= 3.25.
    """
    rows = conn.execute(
        """
        WITH ranked AS (
            SELECT name_of_issuer, cusip, value_thousands, period_of_report,
                ROW_NUMBER() OVER (
                    PARTITION BY period_of_report
                    ORDER BY value_thousands DESC
                ) AS rank
            FROM holdings
            WHERE cik = ?
              AND cusip != '000000000'
              AND cusip IS NOT NULL
              AND value_thousands > 0
        ),
        top_cusips AS (
            SELECT DISTINCT cusip
            FROM ranked
            WHERE rank <= ?
        )
        SELECT h.name_of_issuer, h.cusip, h.value_thousands, h.period_of_report
        FROM holdings h
        INNER JOIN top_cusips tc ON h.cusip = tc.cusip
        WHERE h.cik = ?
          AND h.cusip != '000000000'
          AND h.value_thousands > 0
        ORDER BY h.period_of_report ASC, h.value_thousands DESC
        """,
        (cik, top_n, cik),
    ).fetchall()
    return [dict(r) for r in rows]


def get_top_holdings_timeseries_with_pct(
    conn: sqlite3.Connection, cik: str, top_n: int = 10
) -> list[dict]:
    """
    Same as get_top_holdings_timeseries but also returns pct_portfolio via
    LEFT JOIN to filings.total_value_thousands.
    """
    rows = conn.execute(
        """
        WITH ranked AS (
            SELECT h.name_of_issuer, h.cusip, h.value_thousands, h.period_of_report,
                ROW_NUMBER() OVER (
                    PARTITION BY h.period_of_report
                    ORDER BY h.value_thousands DESC
                ) AS rank
            FROM holdings h
            WHERE h.cik = ?
              AND h.cusip != '000000000'
              AND h.cusip IS NOT NULL
              AND h.value_thousands > 0
        ),
        top_cusips AS (
            SELECT DISTINCT cusip FROM ranked WHERE rank <= ?
        )
        SELECT h.name_of_issuer, h.cusip, h.value_thousands, h.period_of_report,
            CAST(h.value_thousands AS REAL) / NULLIF(f.total_value_thousands, 0) * 100
                AS pct_portfolio
        FROM holdings h
        INNER JOIN top_cusips tc ON h.cusip = tc.cusip
        LEFT JOIN (
            SELECT cik, period_of_report, MAX(total_value_thousands) AS total_value_thousands
            FROM filings
            GROUP BY cik, period_of_report
        ) f ON f.cik = h.cik AND f.period_of_report = h.period_of_report
        WHERE h.cik = ?
          AND h.cusip != '000000000'
          AND h.value_thousands > 0
        ORDER BY h.period_of_report ASC, h.value_thousands DESC
        """,
        (cik, top_n, cik),
    ).fetchall()
    return [dict(r) for r in rows]


def get_top_holdings_multi_fund(
    conn: sqlite3.Connection, ciks: list[str], top_n: int = 10
) -> list[dict]:
    """
    Aggregates value across multiple CIKs per (cusip, period_of_report).
    Picks top-N CUSIPs by peak quarter value. Resolves name_of_issuer from
    the most recent quarter.
    """
    ph = ",".join(["?"] * len(ciks))
    rows = conn.execute(
        f"""
        WITH agg AS (
            SELECT cusip, period_of_report,
                SUM(value_thousands) AS total_value_thousands
            FROM holdings
            WHERE cik IN ({ph})
              AND cusip != '000000000'
              AND cusip IS NOT NULL
              AND value_thousands > 0
            GROUP BY cusip, period_of_report
        ),
        ranked AS (
            SELECT cusip, MAX(total_value_thousands) AS peak_value
            FROM agg GROUP BY cusip
        ),
        top_cusips AS (
            SELECT cusip FROM ranked ORDER BY peak_value DESC LIMIT ?
        ),
        latest_names AS (
            SELECT h.cusip, h.name_of_issuer
            FROM holdings h
            INNER JOIN top_cusips tc ON h.cusip = tc.cusip
            WHERE h.cik IN ({ph})
              AND h.cusip != '000000000'
              AND h.value_thousands > 0
              AND h.period_of_report = (
                  SELECT MAX(h2.period_of_report) FROM holdings h2
                  WHERE h2.cusip = h.cusip AND h2.cik IN ({ph})
              )
            GROUP BY h.cusip
        )
        SELECT ln.name_of_issuer, agg.cusip,
               agg.total_value_thousands AS value_thousands,
               agg.period_of_report
        FROM agg
        INNER JOIN top_cusips tc ON agg.cusip = tc.cusip
        LEFT JOIN latest_names ln ON agg.cusip = ln.cusip
        ORDER BY agg.period_of_report ASC, agg.total_value_thousands DESC
        """,
        (*ciks, top_n, *ciks, *ciks),
    ).fetchall()
    return [dict(r) for r in rows]


def get_latest_fetched_at(conn: sqlite3.Connection, cik: str) -> Optional[str]:
    row = conn.execute(
        "SELECT MAX(fetched_at) AS latest FROM filings WHERE cik = ?",
        (cik,),
    ).fetchone()
    return row["latest"] if row else None


def filing_exists(conn: sqlite3.Connection, accession_number: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM filings WHERE accession_number = ? LIMIT 1",
        (accession_number,),
    ).fetchone()
    return row is not None


def holdings_exist_for_filing(conn: sqlite3.Connection, accession_number: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM holdings WHERE accession_number = ? LIMIT 1",
        (accession_number,),
    ).fetchone()
    return row is not None
