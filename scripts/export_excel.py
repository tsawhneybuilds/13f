"""
Export all holdings to an Excel workbook.

One sheet per fund (most recent filing by default), plus a combined
"All Holdings" sheet. Values are displayed in millions of dollars.

Usage:
    python scripts/export_excel.py                        # latest quarter per fund
    python scripts/export_excel.py --all                  # every quarter per fund
    python scripts/export_excel.py --out my_file.xlsx     # custom output path
    python scripts/export_excel.py --cik 0001067983       # single fund
"""
import sys
import os
import argparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
from db.schema import get_connection, DB_PATH


# ──────────────────────────────────────────────────────────────────────────────
# Queries
# ──────────────────────────────────────────────────────────────────────────────

def _get_funds(conn, cik_filter=None):
    rows = conn.execute(
        "SELECT cik, name, short_name FROM funds ORDER BY short_name"
    ).fetchall()
    funds = [dict(r) for r in rows]
    if cik_filter:
        funds = [f for f in funds if f["cik"] == cik_filter]
    return funds


def _get_holdings(conn, cik, period=None):
    """
    Returns holdings for a fund. If period is given, filters to that quarter;
    otherwise returns all quarters.
    """
    sql = """
        SELECT
            f.short_name            AS fund,
            h.period_of_report      AS period,
            h.name_of_issuer        AS issuer,
            h.cusip,
            h.title_of_class        AS security_class,
            ROUND(h.value_thousands / 1000000.0, 4) AS value_m,
            h.shares_or_prn_amt     AS shares,
            h.sh_prn_type           AS type,
            h.put_call,
            ROUND(
                CAST(h.value_thousands AS REAL)
                / NULLIF(fi.total_value_thousands, 0) * 100,
                2
            ) AS pct_portfolio
        FROM holdings h
        JOIN filings fi  ON fi.accession_number = h.accession_number
        JOIN funds   f   ON f.cik = h.cik
        WHERE h.cik = ?
          AND h.cusip != '000000000'
          AND h.value_thousands > 0
    """
    params = [cik]
    if period:
        sql += " AND h.period_of_report = ?"
        params.append(period)
    sql += " ORDER BY h.period_of_report DESC, h.value_thousands DESC"
    rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def _latest_period(conn, cik):
    row = conn.execute(
        "SELECT MAX(period_of_report) AS p FROM filings WHERE cik = ?", (cik,)
    ).fetchone()
    return row["p"] if row else None


# ──────────────────────────────────────────────────────────────────────────────
# Excel helpers
# ──────────────────────────────────────────────────────────────────────────────

def _safe_sheet_name(name: str) -> str:
    """Excel sheet names: max 31 chars, no [ ] : * ? / \\"""
    for ch in r'[]:*?/\\':
        name = name.replace(ch, "")
    return name[:31]


def _write_sheet(writer, df: pd.DataFrame, sheet_name: str) -> None:
    if df.empty:
        return
    sheet = _safe_sheet_name(sheet_name)
    df.to_excel(writer, sheet_name=sheet, index=False)

    ws = writer.sheets[sheet]
    # Auto-size columns (rough heuristic)
    for col_cells in ws.columns:
        max_len = max(
            len(str(cell.value)) if cell.value is not None else 0
            for cell in col_cells
        )
        ws.column_dimensions[col_cells[0].column_letter].width = min(max_len + 2, 50)


# ──────────────────────────────────────────────────────────────────────────────
# Main
# ──────────────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Export 13F holdings to Excel")
    parser.add_argument("--all", action="store_true", dest="all_periods",
                        help="Export every quarter, not just the latest")
    parser.add_argument("--out", default="holdings_export.xlsx",
                        help="Output file path (default: holdings_export.xlsx)")
    parser.add_argument("--cik", help="Only export this CIK")
    args = parser.parse_args()

    conn = get_connection(DB_PATH)
    funds = _get_funds(conn, cik_filter=args.cik)

    if not funds:
        print("No funds found. Run scripts/seed.py first, or check your --cik value.")
        sys.exit(1)

    all_rows = []
    fund_dfs = {}

    for fund in funds:
        cik = fund["cik"]
        short = fund["short_name"]

        period = None if args.all_periods else _latest_period(conn, cik)
        rows = _get_holdings(conn, cik, period=period)

        if not rows:
            print(f"  SKIP  {short} — no holdings in DB (run seed.py)")
            continue

        df = pd.DataFrame(rows)
        df.rename(columns={
            "fund":          "Fund",
            "period":        "Period",
            "issuer":        "Issuer",
            "cusip":         "CUSIP",
            "security_class":"Security Class",
            "value_m":       "Value ($M)",
            "shares":        "Shares / Par Amt",
            "type":          "SH/PRN",
            "put_call":      "Put/Call",
            "pct_portfolio": "% Portfolio",
        }, inplace=True)

        all_rows.append(df)
        fund_dfs[short] = df
        label = period or "all periods"
        print(f"  OK    {short}: {len(df)} rows ({label})")

    conn.close()

    if not all_rows:
        print("Nothing to export.")
        sys.exit(0)

    combined = pd.concat(all_rows, ignore_index=True)

    out_path = os.path.abspath(args.out)
    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        # Combined sheet first
        _write_sheet(writer, combined, "All Holdings")

        # One sheet per fund
        for short_name, df in fund_dfs.items():
            _write_sheet(writer, df, short_name)

    print(f"\nExported {len(combined):,} rows across {len(fund_dfs)} fund(s) → {out_path}")


if __name__ == "__main__":
    main()
