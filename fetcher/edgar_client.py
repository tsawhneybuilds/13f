"""
edgartools wrapper: fetch 13F filing metadata and holdings for a given CIK.
"""
import os
import time
import logging
from typing import Optional

import pandas as pd
from dotenv import load_dotenv
from edgar import Company, set_identity

load_dotenv()
logger = logging.getLogger(__name__)

# Column name aliases to handle edgartools version differences
_ISSUER_ALIASES = ["nameOfIssuer", "name_of_issuer", "Name of Issuer", "Issuer"]
_CLASS_ALIASES = ["titleOfClass", "title_of_class", "Title of Class", "Class"]
_CUSIP_ALIASES = ["cusip", "CUSIP"]
_VALUE_ALIASES = ["value", "Value", "value_x1000", "value(x$1000)"]
_SHARES_ALIASES = ["sshPrnamt", "ssh_prnamt", "Shares", "shares_or_prn_amt", "shrsOrPrnAmt"]
_SHPRN_ALIASES = ["sshPrnamtType", "ssh_prnamttype", "Shares/PRN type", "sh_prn_type", "shrsorprnamt"]
_PUTCALL_ALIASES = ["putCall", "put_call", "Put/Call"]


def _setup_identity() -> None:
    identity = os.environ.get("EDGAR_IDENTITY")
    if not identity:
        raise EnvironmentError(
            "EDGAR_IDENTITY not set. Add it to .env as: "
            'EDGAR_IDENTITY="Your Name your@email.com"'
        )
    set_identity(identity)


def _find_col(df: pd.DataFrame, aliases: list[str]) -> Optional[str]:
    """Return the first alias that matches a column in df (case-insensitive)."""
    lower_cols = {c.lower(): c for c in df.columns}
    for alias in aliases:
        if alias in df.columns:
            return alias
        if alias.lower() in lower_cols:
            return lower_cols[alias.lower()]
    return None


def _coerce_int(val) -> Optional[int]:
    try:
        return int(float(str(val).replace(",", "").strip()))
    except (ValueError, TypeError):
        return None


def _coerce_float(val) -> Optional[float]:
    try:
        return float(str(val).replace(",", "").strip())
    except (ValueError, TypeError):
        return None


def fetch_filings_metadata(cik: str) -> list[dict]:
    """
    Return metadata for all 13F-HR filings for the given CIK.
    Each dict has: accession_number, filing_date, period_of_report.
    """
    _setup_identity()
    company = Company(cik)
    filings = company.get_filings(form="13F-HR")

    results = []
    for filing in filings:
        try:
            acc = str(filing.accession_number).strip()
            filing_date = str(filing.filing_date).strip() if filing.filing_date else ""
            # period_of_report may be on filing or need to be pulled from header
            period = ""
            if hasattr(filing, "period_of_report") and filing.period_of_report:
                period = str(filing.period_of_report).strip()
            elif hasattr(filing, "reportDate") and filing.reportDate:
                period = str(filing.reportDate).strip()

            if acc and filing_date:
                results.append({
                    "accession_number": acc,
                    "filing_date": filing_date,
                    "period_of_report": period,
                })
        except Exception as e:
            logger.warning("Skipping filing metadata due to error: %s", e)

    return results


def fetch_holdings(accession_number: str, cik: str) -> Optional[list[dict]]:
    """
    Fetch the full holdings infotable for a single 13F-HR filing.
    Returns a list of dicts matching the holdings schema, or None if the
    infotable is empty/unavailable.
    Retries once on HTTP 429 with a 30-second backoff.
    """
    _setup_identity()

    for attempt in range(2):
        try:
            company = Company(cik)
            filings = company.get_filings(form="13F-HR")

            # Find the specific filing by accession number
            target_filing = None
            for f in filings:
                if str(f.accession_number).strip() == accession_number:
                    target_filing = f
                    break

            if target_filing is None:
                logger.warning("Filing %s not found for CIK %s", accession_number, cik)
                return None

            thirteenf = target_filing.obj()
            if thirteenf is None:
                logger.warning("No 13F object for %s", accession_number)
                return None

            df = getattr(thirteenf, "infotable", None)
            if df is None or (hasattr(df, "empty") and df.empty):
                logger.warning("Empty infotable for %s", accession_number)
                return None

            # Normalize column whitespace
            df.columns = [str(c).strip() for c in df.columns]

            # Map columns defensively
            col_issuer = _find_col(df, _ISSUER_ALIASES)
            col_class = _find_col(df, _CLASS_ALIASES)
            col_cusip = _find_col(df, _CUSIP_ALIASES)
            col_value = _find_col(df, _VALUE_ALIASES)
            col_shares = _find_col(df, _SHARES_ALIASES)
            col_shprn = _find_col(df, _SHPRN_ALIASES)
            col_putcall = _find_col(df, _PUTCALL_ALIASES)

            records = []
            for _, row in df.iterrows():
                cusip = str(row[col_cusip]).strip() if col_cusip else None
                value_raw = row[col_value] if col_value else None
                value_thousands = _coerce_int(value_raw)
                shares_raw = row[col_shares] if col_shares else None
                shares = _coerce_float(shares_raw)
                put_call_raw = row[col_putcall] if col_putcall else None
                put_call = str(put_call_raw).strip() if put_call_raw and str(put_call_raw).strip() not in ("", "nan", "None") else None

                records.append({
                    "name_of_issuer": str(row[col_issuer]).strip() if col_issuer else None,
                    "title_of_class": str(row[col_class]).strip() if col_class else None,
                    "cusip": cusip,
                    "value_thousands": value_thousands,
                    "shares_or_prn_amt": shares,
                    "sh_prn_type": str(row[col_shprn]).strip() if col_shprn else None,
                    "put_call": put_call,
                })

            return records if records else None

        except Exception as e:
            err_str = str(e)
            if "429" in err_str and attempt == 0:
                logger.warning("HTTP 429 rate limit hit for %s. Waiting 30s…", accession_number)
                time.sleep(30)
                continue
            logger.error("Error fetching holdings for %s: %s", accession_number, e)
            return None

    return None
