"""
Database schema initialization. Run once to create the SQLite database and tables.
"""
import sqlite3
import os

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "holdings.db")

FUNDS = [
    ("0001350694", "Bridgewater Associates, LP", "Bridgewater"),
    ("0001389507", "Discovery Capital Management, LLC", "Discovery Capital"),
    ("0000923093", "Tudor Investment Corp", "Tudor"),
    # Value / fundamental investors
    ("0001067983", "Berkshire Hathaway Inc.", "Berkshire"),
    ("0001336528", "Pershing Square Capital Management, L.P.", "Pershing Square"),
    ("0001061768", "Baupost Group LLC/MA", "Baupost"),
    ("0001079114", "Greenlight Capital Inc.", "Greenlight"),
    ("0001099281", "Third Avenue Management LLC", "Third Avenue"),
    ("0000732905", "Tweedy, Browne Co LLC", "Tweedy Browne"),
    ("0000905567", "Yacktman Asset Management LP", "Yacktman"),
    ("0001036325", "Davis Selected Advisers", "Davis Selected"),
    ("0000807985", "Southeastern Asset Management Inc/TN/", "Southeastern"),
    ("0000936753", "Ariel Investments, LLC", "Ariel"),
    ("0001056831", "Fairholme Capital Management LLC", "Fairholme"),
    ("0001377581", "First Pacific Advisors, LP", "FPA"),
    ("0001015079", "Brandes Investment Partners, LP", "Brandes"),
    ("0000200217", "Dodge & Cox", "Dodge & Cox"),
    ("0000813917", "Harris Associates L.P.", "Harris/Oakmark"),
    ("0001720792", "Ruane, Cunniff & Goldfarb L.P.", "Sequoia"),
    ("0001164833", "Hotchkis & Wiley Capital Management LLC", "Hotchkis & Wiley"),
    ("0001027796", "Pzena Investment Management LLC", "Pzena"),
    ("0000807249", "GAMCO Investors, Inc.", "GAMCO/Gabelli"),
    ("0001510387", "Gotham Asset Management, LLC", "Gotham"),
]

CREATE_FUNDS = """
CREATE TABLE IF NOT EXISTS funds (
    cik        TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    short_name TEXT NOT NULL
);
"""

CREATE_FILINGS = """
CREATE TABLE IF NOT EXISTS filings (
    accession_number       TEXT PRIMARY KEY,
    cik                    TEXT NOT NULL REFERENCES funds(cik),
    period_of_report       TEXT NOT NULL,
    filing_date            TEXT NOT NULL,
    total_value_thousands  INTEGER,
    num_holdings           INTEGER,
    fetched_at             TEXT NOT NULL
);
"""

CREATE_HOLDINGS = """
CREATE TABLE IF NOT EXISTS holdings (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    accession_number  TEXT NOT NULL REFERENCES filings(accession_number),
    cik               TEXT NOT NULL,
    period_of_report  TEXT NOT NULL,
    name_of_issuer    TEXT,
    title_of_class    TEXT,
    cusip             TEXT,
    value_thousands   INTEGER,
    shares_or_prn_amt REAL,
    sh_prn_type       TEXT,
    put_call          TEXT
);
"""

INDEXES = [
    "CREATE INDEX IF NOT EXISTS idx_filings_cik ON filings(cik);",
    "CREATE INDEX IF NOT EXISTS idx_filings_period ON filings(period_of_report);",
    "CREATE INDEX IF NOT EXISTS idx_holdings_accession ON holdings(accession_number);",
    "CREATE INDEX IF NOT EXISTS idx_holdings_cik_period ON holdings(cik, period_of_report);",
    "CREATE INDEX IF NOT EXISTS idx_holdings_cusip ON holdings(cusip);",
]


def init_db(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Create tables, indexes, and seed funds. Safe to call multiple times."""
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row

    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")

    conn.execute(CREATE_FUNDS)
    conn.execute(CREATE_FILINGS)
    conn.execute(CREATE_HOLDINGS)
    for idx in INDEXES:
        conn.execute(idx)

    for cik, name, short_name in FUNDS:
        conn.execute(
            "INSERT OR IGNORE INTO funds(cik, name, short_name) VALUES (?, ?, ?)",
            (cik, name, short_name),
        )

    conn.commit()
    return conn


def get_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Return a connection to the existing DB (WAL mode, row factory)."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


if __name__ == "__main__":
    conn = init_db()
    print("Database initialized at:", DB_PATH)
    funds = conn.execute("SELECT * FROM funds").fetchall()
    for f in funds:
        print(f"  {f['cik']}  {f['short_name']}")
    conn.close()
