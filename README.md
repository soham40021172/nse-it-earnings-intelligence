# NSE IT Earnings & Cash Conversion Intelligence

An end-to-end financial analytics and data warehouse pipeline for the Indian IT sector, built with **Python**, **`yfinance`**, **PostgreSQL**, **SQL**, and **Streamlit**. It is designed to answer practical equity and corporate finance questions around **operating profitability, earnings quality (cash conversion), balance sheet discipline, and relative valuation** across 10 NSE-listed IT companies.

- **Repository:** https://github.com/soham40021172/nse-it-earnings-intelligence
- **Live Demo (CSV Snapshot Mode):** `https://nse-it-earnings-intelligence-nqdbl76cpvg9jqqbtqttnh.streamlit.app/
- **Business Report:** [docs/PROJECT_REPORT.md](docs/PROJECT_REPORT.md)

---

## Business Questions Answered

1. **Cash conversion and earnings quality:** Which IT firms back accounting profits (`PAT`) with real operating and free cash flow (`CFO/PAT` and `FCF/PAT`) rather than relying on working capital or receivables expansion?
2. **Tier-1 vs. Tier-2 margin dynamics:** How do operating profit margins (`OPM`) and growth profiles compare between large-cap leaders and mid-cap digital and ER&D peers?
3. **Valuation vs. fundamentals and yield:** How do market multiples (`P/E`, `P/S`) and dividend yields line up against cash generation and operating margins?
4. **Balance sheet discipline:** How conservative is leverage (`Debt/Equity`) and receivable collection (`Receivable Days`) across the peer group?

---

## Covered Universe and Normalization Rules

Configured in `config/companies.yaml` across **10 NSE IT companies** (`large_cap` and `mid_cap`):

- **Large Cap:** `TCS`, `INFY`, `HCLTECH`, `WIPRO`, `TECHM`, `LTM.NS`
- **Mid Cap:** `PERSISTENT`, `COFORGE`, `MPHASIS`, `KPITTECH`

### Key Data Standardization Rules

- **INR Crores scaling:** Raw financial statement values and market capitalization are normalized to **INR Crores** (`1e7` divisor).
- **USD-to-INR statement conversion:** Infosys (`INFY`) USD-denominated statements are converted to INR at an `85.0x` FX multiplier (`1.0x` for INR peers) for like-for-like comparison.
- **Dividend yield normalization:** `_normalize_dividend_yield_pct()` in `src/it_earnings/ingest/financials.py` standardizes dividend yields into percentage points (for example, `3.12` for `3.12%`) so percentage-scale fields are never inflated 100x.

---

## Architecture and Dual-Mode Dashboard

- **Ingestion (`src/it_earnings/ingest/`):** Fetches annual and quarterly statements and market snapshots via `yfinance`, caches raw payloads locally (`data/raw/`), validates schemas, and normalizes currencies and units.
- **PostgreSQL warehouse (`sql/schema.sql`, `sql/analytics_queries.sql`):** Stores normalized statements and market snapshots in PostgreSQL (`it_earnings`) and exposes analytical views (`v_it_earnings_ratios`, `v_latest_it_statements`) and live valuation joins.
- **Interactive dashboard (`app/dashboard.py`):** Provides **Peer Snapshot**, **Cash Conversion & Growth**, **Company Deep-Dive**, and **SQL Valuation & Warehouse** views.
  - **Local PostgreSQL mode:** Reads live ratios from `v_it_earnings_ratios` and joins `market_snapshots` with statement metrics in the SQL tab.
  - **Cloud / CSV fallback mode:** Automatically falls back to the latest `data/processed/it_peer_snapshot_*.csv` files when PostgreSQL is not configured. Peer, cash-conversion, and company trend views stay active, while the live SQL valuation joins run only with a local PostgreSQL instance.

---

## Repository Structure

```text
nse-it-earnings-intelligence/
├── app/
│   └── dashboard.py                 # Streamlit dashboard entrypoint
├── config/
│   └── companies.yaml               # Target 10 NSE IT tickers and tier metadata
├── data/
│   ├── processed/                   # Peer snapshot CSVs for dashboard and fallback use
│   └── raw/                         # Cached raw ingestion payloads (gitignored)
├── docs/
│   ├── images/                      # Local PostgreSQL and SQL tab screenshots
│   └── PROJECT_REPORT.md            # Executive findings, LinkedIn and resume copy
├── sql/
│   ├── schema.sql                   # PostgreSQL DDL definitions
│   └── analytics_queries.sql        # Analytical ratios and valuation SQL views
├── src/
│   └── it_earnings/
│       ├── analytics/               # Ratio and peer benchmark logic
│       ├── db/                      # DB connection and idempotent repository writes
│       ├── ingest/                  # yfinance ingestion, normalization, validation
│       ├── reporting/               # Digest and summary utilities
│       └── cli.py                   # CLI commands
├── tests/                           # pytest unit test suite
├── .env.example                     # Example environment variables
├── .gitignore
└── pyproject.toml
```

---

## Quickstart and Local Setup

### 1. Environment and dependencies

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e .
pip install streamlit pandas numpy pyyaml loguru yfinance pytest python-dotenv
```

Copy `.env.example` to `.env` and set your PostgreSQL connection string:

```
DATABASE_URL=postgresql+psycopg2://<user>:<password>@localhost:5432/it_earnings
```

### 2. Initialize the PostgreSQL schema and views

```powershell
psql "postgresql://<user>:<password>@localhost:5432/it_earnings" -f sql/schema.sql
psql "postgresql://<user>:<password>@localhost:5432/it_earnings" -f sql/analytics_queries.sql
```

### 3. Run ingestion, tests, and the dashboard

```powershell
# Run data ingestion (replace with your actual CLI command from src/it_earnings/cli.py)
python -m it_earnings.cli

# Run unit tests
python -m pytest -v

# Launch the interactive Streamlit dashboard
python -m streamlit run app\dashboard.py
```

---

## PostgreSQL and Valuation Screenshots

Screenshots are stored under `docs/images/`:

- **Peer Snapshot and KPIs backed by PostgreSQL (`v_it_earnings_ratios`):**

  ![Peer Snapshot](docs/images/peer_snapshot_psql.png)

- **SQL Valuation and Warehouse tab joining `market_snapshots` with the latest statement metrics:**

  ![SQL Valuation and Warehouse](docs/images/sql_valuation_warehouse.png)

---

## Disclaimer

Financial figures and market snapshots are gathered for educational, analytical, and portfolio demonstration purposes and do not constitute investment advice.