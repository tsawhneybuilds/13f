# 13F Holdings Viewer

A Streamlit dashboard for exploring 13F filings from hedge funds. Pulls data directly from SEC EDGAR and stores it locally in a SQLite database. Currently tracks **Bridgewater Associates**, **Discovery Capital Management**, and **Tudor Investment Corp**.

## Prerequisites

- Python 3.10+
- A free SEC EDGAR identity (name + email) — required by EDGAR's fair-use policy

## Setup

### 1. Clone and install dependencies

```bash
git clone <repo-url>
cd 13f
pip install -r requirements.txt
```

### 2. Configure your EDGAR identity

Create a `.env` file in the project root:

```
EDGAR_IDENTITY="Your Name your@email.com"
```

> EDGAR requires this to identify API users. Any name and real email works.

### 3. Seed the database

This fetches all 13F-HR filings for the tracked funds from EDGAR and stores them locally. It takes **5–10 minutes** on the first run.

```bash
python scripts/seed.py
```

The database is saved to `data/holdings.db`. The script is idempotent — re-running it skips already-fetched filings.

**Options:**

```bash
# Seed a single fund by CIK
python scripts/seed.py --cik 0001350694

# Limit filings per fund (useful for a quick test run)
python scripts/seed.py --limit 3
```

| Fund | CIK |
|---|---|
| Bridgewater Associates, LP | 0001350694 |
| Discovery Capital Management, LLC | 0001389507 |
| Tudor Investment Corp | 0000923093 |

### 4. Run the app

```bash
streamlit run app/main.py
```

The app opens at `http://localhost:8501` by default.

## Project Structure

```
13f/
├── app/
│   ├── main.py          # Streamlit entry point
│   ├── sidebar.py       # Fund selector sidebar
│   ├── charts.py        # Portfolio charts
│   └── filings_view.py  # Holdings table view
├── db/
│   ├── schema.py        # SQLite schema + init
│   └── queries.py       # Read queries
├── fetcher/
│   ├── edgar_client.py  # EDGAR API wrapper
│   └── db_writer.py     # Writes filings to DB
├── scripts/
│   └── seed.py          # Database seeding script
├── data/
│   └── holdings.db      # SQLite database (auto-created)
└── requirements.txt
```
