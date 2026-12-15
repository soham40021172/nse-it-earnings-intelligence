# NSE IT Earnings & Cash Conversion Intelligence

[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-Warehouse-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-Dashboard-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?logo=pytest&logoColor=white)](https://docs.pytest.org/)
[![Data](https://img.shields.io/badge/data-yfinance-informational)](https://github.com/ranaroussi/yfinance)

An end-to-end financial analytics and data warehouse pipeline for the Indian IT services sector. It ingests public financial statements and market data for 10 NSE-listed companies, normalizes them into a PostgreSQL warehouse, and serves the results through an interactive Streamlit dashboard focused on **earnings quality, cash conversion, balance sheet discipline, and relative valuation**.

| | |
|---|---|
| **Live demo** | [Streamlit app](https://nse-it-earnings-intelligence-nqdbl76cpvg9jqqbtqttnh.streamlit.app/) |
| **Repository** | [github.com/soham40021172/nse-it-earnings-intelligence](https://github.com/soham40021172/nse-it-earnings-intelligence) |
| **Business report** | [`Report/NSE_IT_Earnings_Business_Report_v2.pdf`](Report/NSE_IT_Earnings_Business_Report_v2.pdf) |

---

## Table of Contents

- [Overview](#overview)
- [Business Questions](#business-questions)
- [Coverage Universe](#coverage-universe)
- [Architecture](#architecture)
- [Metric Definitions](#metric-definitions)
- [Data Normalization Rules](#data-normalization-rules)
- [Dashboard](#dashboard)
- [Screenshots](#screenshots)
- [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
- [Configuration](#configuration)
- [Testing](#testing)
- [Deployment](#deployment)
- [Project Evolution](#project-evolution)
- [Known Limitations](#known-limitations)
- [Roadmap](#roadmap)
- [Disclaimer](#disclaimer)

---

## Overview

Reported profit alone says little about the quality of an IT services business. This project asks whether accounting earnings are backed by real cash, and whether valuation, margins and balance sheet strength justify what the market is paying.

**Purpose:** give analysts and investors a reproducible, SQL-driven view of peer fundamentals.
**Problem:** public financial data is fragmented, inconsistently denominated (INR vs USD) and unscaled, which makes peer comparison error-prone.
**Solution:** an automated pipeline that fetches, validates, normalizes and stores the data in a relational warehouse, with analytical views and a dashboard on top.

---

## Business Questions

1. **Cash conversion and earnings quality:** Which firms back `PAT` with real operating and free cash flow (`CFO/PAT`, `FCF/PAT`) rather than relying on working capital or receivables expansion?
2. **Tier-1 vs. Tier-2 dynamics:** How do operating margins (`OPM`) and growth compare between large-cap leaders and mid-cap digital and ER&D peers?
3. **Valuation vs. fundamentals:** How do multiples (`P/E`, `P/S`) and dividend yield line up against cash generation and margins?
4. **Balance sheet discipline:** How conservative is leverage (`Debt/Equity`) and how quickly do firms collect receivables (`Receivable Days`)?

---

## Coverage Universe

Configured in [`config/companies.yaml`](config/companies.yaml).

| Tier | Tickers |
|---|---|
| **Large Cap** | `TCS`, `INFY`, `HCLTECH`, `WIPRO`, `TECHM`, `LTM.NS` |
| **Mid Cap** | `PERSISTENT`, `COFORGE`, `MPHASIS`, `KPITTECH` |

Adding or removing a company requires only a change to the YAML file, with no code changes.

---

## Architecture

```mermaid
flowchart LR
    A[yfinance API] --> B[Ingestion<br/>fetch · cache · validate]
    B --> C[Normalization<br/>INR Cr · FX · yield %]
    C --> D[(PostgreSQL<br/>Supabase / local)]
    D --> E[SQL Views<br/>v_it_earnings_ratios<br/>v_latest_it_statements]
    E --> F[Streamlit Dashboard]
    G[(Processed CSV<br/>snapshot)] -.fallback.-> F
```

| Layer | Location | Responsibility |
|---|---|---|
| **Ingestion** | `src/it_earnings/ingest/` | Fetch annual and quarterly statements and market snapshots, cache raw payloads in `data/raw/`, validate schemas, normalize units and currency. |
| **Warehouse** | `sql/schema.sql`, `sql/analytics_queries.sql`, `src/it_earnings/db/` | Relational schema, idempotent repository writes, analytical views and valuation joins on `market_snapshots`. |
| **Analytics** | `src/it_earnings/analytics/` | Ratio calculation and peer benchmarking logic. |
| **Reporting** | `src/it_earnings/reporting/` | Digest and summary utilities. |
| **Presentation** | `app/dashboard.py` | Executive-style Streamlit dashboard with live and fallback data modes. |
| **CLI** | `src/it_earnings/cli.py` | Pipeline orchestration (`run-all` and individual stages). |

---

## Metric Definitions

| Metric | Definition | Interpretation |
|---|---|---|
| `OPM` | Operating profit ÷ Revenue | Core operating profitability |
| `CFO/PAT` | Cash flow from operations ÷ Profit after tax | Above 1.0x suggests earnings are cash-backed |
| `FCF/PAT` | (CFO − Capex) ÷ Profit after tax | Cash left for shareholders after reinvestment |
| `Debt/Equity` | Total debt ÷ Shareholders' equity | Leverage and balance sheet conservatism |
| `Receivable Days` | Trade receivables ÷ Revenue × 365 | Collection efficiency |
| `P/E`, `P/S` | Market cap ÷ PAT, Market cap ÷ Revenue | Relative valuation |
| `Dividend Yield (%)` | Annual dividend ÷ Price, in percentage points | Income return |

---

## Data Normalization Rules

- **INR Crores scaling:** statement values and market capitalization are divided by `1e7` so every figure is in INR Crores.
- **USD-to-INR conversion:** Infosys (`INFY`) statements are converted with a fixed `85.0x` FX multiplier (`1.0x` for INR reporters) for like-for-like comparison.
- **Dividend yield normalization:** `_normalize_dividend_yield_pct()` in `src/it_earnings/ingest/financials.py` standardizes yields to percentage points (for example, `3.12` for 3.12%), so values are never inflated 100x.
- **Idempotent loads:** repository writes are safe to re-run without creating duplicates.

---

## Dashboard

The dashboard opens with executive framing (Purpose / Problem / Solution), question-led KPI cards, and non-stacked side-by-side charts. Tables and notes are collapsible.

| Tab | Content |
|---|---|
| **Cash Conversion** | `CFO/PAT` and `FCF/PAT` comparison across peers |
| **Peer Snapshot** | Margins, growth, leverage and receivable days side by side |
| **Company Deep-Dive** | Single-company drill-down |
| **SQL Valuation & Warehouse** | Valuation multiples joined with statement metrics from `market_snapshots` |

**Data modes**

- **Live PostgreSQL:** queries `v_it_earnings_ratios` and joins `market_snapshots`. Uses `st.secrets["DATABASE_URL"]` on Streamlit Community Cloud and `.env` locally.
- **CSV fallback:** falls back automatically to the latest `data/processed/it_peer_snapshot_*.csv` when the database is unreachable, so the app never shows a blank screen.

---

## Screenshots

> Screenshots live in [`Screenshots/`](Screenshots/). Update the filenames below to match your files.

**Cash Conversion and Peer Snapshot (PostgreSQL-backed, `v_it_earnings_ratios`)**

![Cash Conversion and Peer Snapshot](Screenshots/cash_conversion_peer_snapshot.png)

**SQL Valuation and Warehouse (`market_snapshots` joined with statement metrics)**

![SQL Valuation and Warehouse](Screenshots/sql_valuation_warehouse.png)

---

## Repository Structure

```text
nse-it-earnings-intelligence/
├── app/
│   └── dashboard.py                 # Streamlit dashboard entrypoint
├── config/
│   └── companies.yaml               # 10 NSE IT tickers and tier metadata
├── data/
│   ├── processed/                   # Peer snapshot CSVs (dashboard + fallback)
│   └── raw/                         # Cached raw payloads (gitignored)
├── Report/                          # Business report PDFs
├── Screenshots/                     # Dashboard and warehouse screenshots
├── sql/
│   ├── schema.sql                   # PostgreSQL DDL
│   └── analytics_queries.sql        # Analytical views and valuation SQL
├── src/
│   └── it_earnings/
│       ├── analytics/               # Ratio and peer benchmark logic
│       ├── db/                      # Connection handling, idempotent writes
│       ├── ingest/                  # yfinance ingestion, normalization, validation
│       ├── reporting/               # Digest and summary utilities
│       └── cli.py                   # CLI entrypoint
├── tests/                           # pytest unit tests
├── .env.example                     # Example environment variables
├── .gitignore
├── packages.txt                     # Streamlit Cloud system packages
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## Getting Started

### Prerequisites

- Python 3.10+
- PostgreSQL 14+ (local or hosted, e.g. Supabase)
- `psql` client on your PATH

### 1. Clone and install

```powershell
git clone https://github.com/soham40021172/nse-it-earnings-intelligence.git
cd nse-it-earnings-intelligence

python -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -e .
pip install -r requirements.txt
```

On macOS/Linux, activate with `source .venv/bin/activate`.

### 2. Configure environment

Copy `.env.example` to `.env` and set your connection string:

```env
DATABASE_URL=postgresql+psycopg2://<user>:<password>@localhost:5432/it_earnings
```

### 3. Initialize the schema and views

```powershell
psql "postgresql://<user>:<password>@localhost:5432/it_earnings" -f sql/schema.sql
psql "postgresql://<user>:<password>@localhost:5432/it_earnings" -f sql/analytics_queries.sql
```

### 4. Run the pipeline

```powershell
python -m it_earnings.cli run-all --period-type annual
```

### 5. Launch the dashboard

```powershell
python -m streamlit run app\dashboard.py
```

---

## Configuration

| Variable | Where | Purpose |
|---|---|---|
| `DATABASE_URL` | `.env` (local) / `st.secrets` (cloud) | PostgreSQL connection string |
| `PGSSLMODE` | environment | Set to `require` for hosted databases such as Supabase |

Never commit `.env` or secrets. `data/raw/` is gitignored.

---

## Testing

```powershell
python -m pytest -v
```

The suite covers ingestion normalization (including dividend yield scaling and currency conversion), ratio calculations and repository behavior.

---

## Deployment

The dashboard is deployed on **Streamlit Community Cloud** and backed by a **Supabase PostgreSQL** instance.

1. Add `DATABASE_URL` under **App settings → Secrets**:
   ```toml
   DATABASE_URL = "postgresql+psycopg2://<user>:<password>@<host>:5432/<db>"
   ```
2. Ensure `packages.txt` contains `postgresql-client`.
3. Set `PGSSLMODE=require` for the hosted database.

---

## Project Evolution

**v1: Core pipeline and snapshot app**
- Ingestion, normalization and ratio modules
- Relational SQL schema and views
- Unit tests, initial report
- Streamlit app on processed CSV snapshots

**v2: Live cloud warehouse, executive UI and upgraded report**
- Dashboard connected to live Supabase PostgreSQL, with CSV fallback preserved
- Dashboard restructured around Purpose / Problem / Solution, question-led KPIs and side-by-side charts
- Updated business report covering v2 architecture and cash-conversion caveats

---

## Known Limitations

- **Data source:** `yfinance` is an unofficial wrapper around Yahoo Finance. Coverage, field names and history depth can change without notice and may differ from audited filings.
- **Static FX rate:** `INFY` is converted at a fixed `85.0` INR/USD rather than a period-specific rate, which can distort historical comparisons.
- **Cash conversion is noisy:** single-year `CFO/PAT` can swing on working capital timing, acquisitions and one-off items. Interpret it alongside multi-year trends.
- **Fiscal year alignment:** Indian IT companies share a March year-end, but mid-year restatements and ticker changes may affect continuity.
- **Not investment advice:** see the disclaimer below.

---

## Roadmap

- [ ] Multi-year trend view for cash conversion (3 to 5 year rolling averages)
- [ ] Period-specific FX rates instead of a fixed multiplier
- [ ] Scheduled ingestion (GitHub Actions or cron) with data freshness indicator
- [ ] CI pipeline running `pytest` and linting on every push
- [ ] Data quality checks and alerts for missing or anomalous fields

---

## Disclaimer

Financial figures and market snapshots are gathered for educational, analytical and portfolio demonstration purposes. They do not constitute investment advice. Verify all figures against official company filings before making any decision.