CREATE TABLE IF NOT EXISTS companies (
    company_id SERIAL PRIMARY KEY,
    symbol VARCHAR(20) NOT NULL UNIQUE,
    yf_ticker VARCHAR(30) NOT NULL UNIQUE,
    company_name VARCHAR(150) NOT NULL,
    tier VARCHAR(20) NOT NULL CHECK (tier IN ('large_cap', 'mid_cap')),
    sector VARCHAR(80) NOT NULL DEFAULT 'Information Technology',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS financial_statements (
    statement_id BIGSERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES companies(company_id) ON DELETE CASCADE,
    period_end DATE NOT NULL,
    period_type VARCHAR(12) NOT NULL CHECK (period_type IN ('annual', 'quarterly')),
    source VARCHAR(40) NOT NULL,
    revenue_cr NUMERIC(18, 2),
    operating_income_cr NUMERIC(18, 2),
    net_income_cr NUMERIC(18, 2),
    operating_cash_flow_cr NUMERIC(18, 2),
    capex_cr NUMERIC(18, 2),
    total_assets_cr NUMERIC(18, 2),
    total_equity_cr NUMERIC(18, 2),
    total_debt_cr NUMERIC(18, 2),
    receivables_cr NUMERIC(18, 2),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_company_period_type UNIQUE (company_id, period_end, period_type)
);

CREATE TABLE IF NOT EXISTS market_snapshots (
    snapshot_id BIGSERIAL PRIMARY KEY,
    company_id INT NOT NULL REFERENCES companies(company_id) ON DELETE CASCADE,
    as_of_date DATE NOT NULL,
    current_price NUMERIC(14, 2),
    market_cap_cr NUMERIC(18, 2),
    trailing_pe NUMERIC(12, 2),
    dividend_yield_pct NUMERIC(8, 2),
    source VARCHAR(40) NOT NULL,
    CONSTRAINT uq_company_snapshot_date UNIQUE (company_id, as_of_date)
);

CREATE INDEX IF NOT EXISTS idx_fin_stmt_company_period
    ON financial_statements (company_id, period_type, period_end DESC);