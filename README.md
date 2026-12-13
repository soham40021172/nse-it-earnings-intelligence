# NSE IT Sector Earnings and Cash Conversion Pipeline

An end-to-end data engineering and financial analytics project that ingests financial statements for 10 NSE-listed IT companies, stores them in PostgreSQL, computes key ratios, and presents the results in an interactive Streamlit dashboard.

---

## Project Summary

This project answers one question: **which Indian IT companies grow profitably and turn their profits into real cash?**

It pulls annual and quarterly financials and market snapshots for large-cap and mid-cap IT companies, normalizes everything to INR Crores, and loads it into a relational warehouse. It then calculates growth, profitability, cash conversion, leverage, and valuation metrics, and serves them through SQL views and a dashboard that falls back to local CSV files if the database is unavailable.

| Item | Detail |
|---|---|
| Domain | Equity research and financial analytics |
| Coverage | 10 NSE IT companies (6 large cap, 4 mid cap) |
| Core stack | Python, pandas, yfinance, PostgreSQL, SQL, Streamlit, pytest |
| Outputs | Warehouse tables, analytical SQL views, CSV snapshots, Markdown peer digests, dashboard |

---

## Companies Covered

Defined in `config/companies.yaml` and tagged by tier.

| Tier | Companies |
|---|---|
| Large Cap | TCS, INFY, HCLTECH, WIPRO, TECHM, LTM.NS |
| Mid Cap | PERSISTENT, COFORGE, MPHASIS, KPITTECH |

Adding or removing a company requires only a change to the config file, not to the code.

---

## What the Pipeline Measures

| Category | Metrics |
|---|---|
| Growth | Year-over-year and sequential (quarter-over-quarter) changes, calendar-aware |
| Operating profitability | Operating Profit Margin (OPM), net margin |
| Cash conversion | CFO / PAT and FCF / PAT |
| Balance sheet discipline | Debt / Equity, Receivable Days |
| Market valuation | Snapshot of market data per company |

**Why cash conversion matters:** reported profit can be inflated by accruals, while operating cash flow and free cash flow show whether earnings are backed by cash. A company with high margins but a low CFO / PAT ratio deserves closer scrutiny. This project makes that comparison quick across peers.

---

## Architecture

```
          config/companies.yaml
                    |
                    v
        ingest/financials.py
   (fetch, normalize to INR Crores, FX handling)
          |                       |
          v                       v
   PostgreSQL warehouse     data/processed/
   (upsert, constraints)    (CSV + Markdown digests)
          |                       |
          v                       |
  sql/analytics_queries.sql       |
  (views and audit queries)       |
          |                       |
          +-----------+-----------+
                      |
                      v
              app/dashboard.py
     (reads PostgreSQL, falls back to CSV)
```

### Project Layout

```
nse-it-earnings-pipeline/
|-- config/
|   `-- companies.yaml          Company universe, tier tags, ticker mappings
|-- ingest/
|   `-- financials.py           Data fetching, normalization, caching, export
|-- analytics/
|   `-- ratios.py               Margins, cash conversion, leverage, growth
|-- sql/
|   |-- schema.sql              Tables, constraints, indexes
|   `-- analytics_queries.sql   Views and analytical queries
|-- data/
|   `-- processed/              CSV snapshots and Markdown peer digests
|-- app/
|   `-- dashboard.py            Streamlit dashboard
|-- tests/                      pytest unit tests
`-- requirements.txt
```

---

## Key Highlights

- **End-to-end warehouse design:** Combines config-driven ingestion (`config/companies.yaml`), relational tables with uniqueness constraints and idempotent upserts (`companies`, `financial_statements`, `market_snapshots`), and SQL views (`v_it_earnings_ratios`, `v_latest_it_statements`).
- **Explicit financial normalization:** Standardizes all figures to INR Crores (`1e7` divisor), converts USD-reported `INFY` statements at a configurable `85.0` INR/USD rate while keeping INR peers at `1.0`, and guards ratio edge cases (zero or negative PAT, missing values, negative equity).
- **Resilient dual-source dashboard:** Streamlit reads directly from PostgreSQL views and automatically falls back to local processed CSVs when the database is offline.
- **Automated test coverage:** `pytest` suite covering FX scaling, ratio edge cases, connection URL parsing, domain validation, and FCF and equity calculations.

---

## Setup

### 1. Clone the repository and install dependencies

```bash
git clone <your-repo-url>
cd nse-it-earnings-pipeline
python -m venv .venv
```

Activate the virtual environment:

- Windows (PowerShell): `.venv\Scripts\Activate.ps1`
- macOS / Linux: `source .venv/bin/activate`

Install packages:

```bash
python -m pip install -r requirements.txt
```

### 2. Configure the database connection

Create a `.env` file in the project root:

```
DATABASE_URL=postgresql+psycopg2://postgres:your_password@localhost:5432/it_earnings
```

### 3. Create the database and apply schema and views

```bash
psql -h localhost -p 5432 -U postgres -d postgres -c "CREATE DATABASE it_earnings;"
psql "postgresql://postgres:your_password@localhost:5432/it_earnings" -f sql/schema.sql
psql "postgresql://postgres:your_password@localhost:5432/it_earnings" -f sql/analytics_queries.sql
```

---

## Usage

Note: on Windows workstations where `.exe` shims such as `pytest.exe` or `streamlit.exe` are restricted by Application Control, invoke modules via `python -m`.

Run data ingestion and generate processed outputs:

```bash
python -m ingest.financials
```

Run the unit test suite:

```bash
python -m pytest -v
```

Launch the Streamlit dashboard:

```bash
python -m streamlit run app/dashboard.py
```

---

## Design Decisions

**Why PostgreSQL alongside CSV files?**

- **Historical retention:** `yfinance` limits lookback depth and may revise past figures. PostgreSQL accumulates annual, quarterly, and snapshot records across runs without losing earlier data.
- **Relational integrity:** Foreign keys, unique constraints, and SQL views give a single structured source for tables, charts, and ad-hoc queries.
- **Portability:** CSV exports in `data/processed/` keep local inspection simple and provide an offline fallback.

**Why normalize everything to INR Crores?**

Comparing companies is only meaningful on a common unit and currency. Normalizing at ingestion keeps every downstream calculation consistent.

---

## Limitations and Possible Extensions

- Data comes from `yfinance`, which is convenient but not an official exchange filing feed; figures should be cross-checked before investment use.
- The INFY conversion uses a fixed FX rate, which is a simplification; period-specific historical exchange rates would be more precise.
- Possible extensions: scheduled ingestion, additional NSE sectors, composite peer ranking scores, and automated validation checks against exchange filings.

---

## Disclaimer

This project is for educational and analytical purposes only and does not constitute investment advice.