"""
Idempotent seed script: fetches all 13F-HR filings for the 3 configured funds
and writes them into the local SQLite database.

Usage:
    python scripts/seed.py                  # seed all funds
    python scripts/seed.py --cik 0001350694 # seed one fund by CIK
    python scripts/seed.py --limit 3        # limit filings per fund (for testing)
"""
import sys
import os
import argparse
import logging

# Allow running from the project root
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from db.schema import init_db, FUNDS
from db.queries import get_all_funds, filing_exists, holdings_exist_for_filing
from fetcher.edgar_client import fetch_filings_metadata, fetch_holdings
from fetcher.db_writer import write_filing_with_holdings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)


def seed_fund(conn, cik: str, short_name: str, limit: int = 0) -> None:
    logger.info("=== Seeding %s (CIK %s) ===", short_name, cik)

    logger.info("Fetching filing metadata…")
    try:
        metadata = fetch_filings_metadata(cik)
    except Exception as e:
        logger.error("Failed to fetch metadata for %s: %s", short_name, e)
        return

    if not metadata:
        logger.warning("No 13F-HR filings found for %s", short_name)
        return

    logger.info("Found %d filings", len(metadata))

    if limit:
        metadata = metadata[:limit]
        logger.info("Limiting to %d filings (--limit flag)", limit)

    new_count = 0
    skipped_count = 0
    error_count = 0

    for i, filing_meta in enumerate(metadata, 1):
        acc = filing_meta["accession_number"]
        period = filing_meta["period_of_report"]
        filing_date = filing_meta["filing_date"]

        # Skip if we already have holdings for this filing
        if holdings_exist_for_filing(conn, acc):
            logger.info("[%d/%d] SKIP  %s  %s (already in DB)", i, len(metadata), period, acc)
            skipped_count += 1
            continue

        logger.info("[%d/%d] FETCH %s  %s", i, len(metadata), period, acc)

        try:
            holdings = fetch_holdings(acc, cik)
        except Exception as e:
            logger.error("Error fetching holdings for %s: %s", acc, e)
            error_count += 1
            continue

        if not holdings:
            logger.warning("Empty holdings for %s — inserting filing stub only", acc)
            # Still record the filing so we don't re-attempt every run
            from fetcher.db_writer import insert_filing, update_filing_totals
            with conn:
                insert_filing(conn, acc, cik, period, filing_date)
                update_filing_totals(conn, acc, 0, 0)
            skipped_count += 1
            continue

        result = write_filing_with_holdings(
            conn=conn,
            accession_number=acc,
            cik=cik,
            period_of_report=period,
            filing_date=filing_date,
            holdings=holdings,
        )

        if result.get("skipped"):
            skipped_count += 1
        else:
            new_count += 1
            total_m = (result.get("total_value_thousands") or 0) / 1000
            logger.info(
                "  -> Wrote %d holdings, total $%s M",
                result["num_holdings"],
                f"{total_m:,.0f}",
            )

    logger.info(
        "Done %s: %d new, %d skipped, %d errors",
        short_name, new_count, skipped_count, error_count,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Seed 13F holdings database")
    parser.add_argument("--cik", help="Only seed this CIK")
    parser.add_argument("--limit", type=int, default=0,
                        help="Max filings per fund (0 = all, useful for testing)")
    args = parser.parse_args()

    conn = init_db()
    logger.info("Database initialized.")

    funds = get_all_funds(conn)

    if args.cik:
        funds = [f for f in funds if f["cik"] == args.cik]
        if not funds:
            logger.error("CIK %s not found in funds table", args.cik)
            sys.exit(1)

    for fund in funds:
        seed_fund(conn, fund["cik"], fund["short_name"], limit=args.limit)

    conn.close()
    logger.info("Seeding complete.")


if __name__ == "__main__":
    main()
