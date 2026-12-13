-- ============================================================================
-- 1. Views for Ratios & Latest Period Statements
-- ============================================================================

CREATE OR REPLACE VIEW v_it_earnings_ratios AS
WITH joined_stmts AS (
    SELECT
        f.statement_id,
        c.company_id,
        c.symbol,
        c.yf_ticker,
        c.company_name,
        c.tier,
        c.sector,
        f.period_type,
        f.period_end,
        f.source,
        f.revenue_cr,
        f.operating_income_cr,
        f.net_income_cr,
        f.operating_cash_flow_cr,
        f.capex_cr,
        (f.operating_cash_flow_cr - f.capex_cr) AS free_cash_flow_cr,
        f.total_assets_cr,
        f.total_equity_cr,
        f.total_debt_cr,
        f.receivables_cr,
        CASE
            WHEN f.period_type = 'annual' THEN 365.0
            ELSE 91.25
        END AS days_factor,
        CASE
            WHEN f.period_type = 'annual' THEN 1
            ELSE 4
        END AS yoy_lag,
        LAG(f.revenue_cr, 1) OVER (
            PARTITION BY c.company_id, f.period_type
            ORDER BY f.period_end
        ) AS prev_revenue_cr,
        LAG(f.net_income_cr, 1) OVER (
            PARTITION BY c.company_id, f.period_type
            ORDER BY f.period_end
        ) AS prev_net_income_cr,
        LAG(f.revenue_cr, CASE WHEN f.period_type = 'annual' THEN 1 ELSE 4 END) OVER (
            PARTITION BY c.company_id, f.period_type
            ORDER BY f.period_end
        ) AS yoy_revenue_cr,
        LAG(f.net_income_cr, CASE WHEN f.period_type = 'annual' THEN 1 ELSE 4 END) OVER (
            PARTITION BY c.company_id, f.period_type
            ORDER BY f.period_end
        ) AS yoy_net_income_cr
    FROM financial_statements f
    JOIN companies c
        ON c.company_id = f.company_id
)
SELECT
    statement_id,
    company_id,
    symbol,
    yf_ticker,
    company_name,
    tier,
    sector,
    period_type,
    period_end,
    source,
    revenue_cr,
    operating_income_cr,
    net_income_cr,
    operating_cash_flow_cr,
    capex_cr,
    free_cash_flow_cr,
    total_assets_cr,
    total_equity_cr,
    total_debt_cr,
    receivables_cr,
    ROUND(((operating_income_cr / NULLIF(revenue_cr, 0)) * 100)::numeric, 2) AS operating_margin_pct,
    ROUND(((net_income_cr / NULLIF(revenue_cr, 0)) * 100)::numeric, 2) AS net_margin_pct,
    ROUND(((net_income_cr / NULLIF(total_equity_cr, 0)) * 100)::numeric, 2) AS roe_pct,
    ROUND(((net_income_cr / NULLIF(total_assets_cr, 0)) * 100)::numeric, 2) AS roa_pct,
    ROUND((operating_cash_flow_cr / NULLIF(net_income_cr, 0))::numeric, 2) AS cfo_to_pat_ratio,
    ROUND(((operating_cash_flow_cr - capex_cr) / NULLIF(net_income_cr, 0))::numeric, 2) AS fcf_to_pat_ratio,
    ROUND((total_debt_cr / NULLIF(total_equity_cr, 0))::numeric, 2) AS debt_to_equity,
    ROUND(((receivables_cr / NULLIF(revenue_cr, 0)) * days_factor)::numeric, 1) AS receivable_days,
    ROUND((((revenue_cr - prev_revenue_cr) / NULLIF(ABS(prev_revenue_cr), 0)) * 100)::numeric, 2) AS revenue_prev_pct,
    ROUND((((net_income_cr - prev_net_income_cr) / NULLIF(ABS(prev_net_income_cr), 0)) * 100)::numeric, 2) AS pat_prev_pct,
    ROUND((((revenue_cr - yoy_revenue_cr) / NULLIF(ABS(yoy_revenue_cr), 0)) * 100)::numeric, 2) AS revenue_yoy_pct,
    ROUND((((net_income_cr - yoy_net_income_cr) / NULLIF(ABS(yoy_net_income_cr), 0)) * 100)::numeric, 2) AS pat_yoy_pct
FROM joined_stmts;


CREATE OR REPLACE VIEW v_latest_it_statements AS
SELECT DISTINCT ON (symbol, period_type)
    symbol,
    company_name,
    tier,
    period_type,
    period_end,
    revenue_cr,
    operating_income_cr,
    net_income_cr,
    operating_cash_flow_cr,
    capex_cr,
    free_cash_flow_cr,
    total_equity_cr,
    total_debt_cr,
    receivables_cr,
    operating_margin_pct,
    net_margin_pct,
    roe_pct,
    cfo_to_pat_ratio,
    fcf_to_pat_ratio,
    debt_to_equity,
    receivable_days,
    revenue_prev_pct,
    pat_prev_pct,
    revenue_yoy_pct,
    pat_yoy_pct
FROM v_it_earnings_ratios
ORDER BY symbol, period_type, period_end DESC;


-- ============================================================================
-- 2. Peer Snapshot vs. Sector Medians (Change :period_type to 'quarterly' as needed)
-- ============================================================================

WITH latest_period AS (
    SELECT *
    FROM v_latest_it_statements
    WHERE period_type = 'annual'
),
medians AS (
    SELECT
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY operating_margin_pct) AS med_opm,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY cfo_to_pat_ratio) AS med_cfo_pat,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY fcf_to_pat_ratio) AS med_fcf_pat,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY debt_to_equity) AS med_de,
        PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY receivable_days) AS med_dso
    FROM latest_period
)
SELECT
    l.symbol,
    l.tier,
    l.period_end,
    l.revenue_cr,
    l.net_income_cr,
    l.operating_margin_pct,
    ROUND((l.operating_margin_pct - m.med_opm)::numeric, 2) AS opm_spread_vs_median,
    l.cfo_to_pat_ratio,
    ROUND((l.cfo_to_pat_ratio - m.med_cfo_pat)::numeric, 2) AS cfo_pat_spread_vs_median,
    l.fcf_to_pat_ratio,
    l.debt_to_equity,
    l.receivable_days
FROM latest_period l
CROSS JOIN medians m
ORDER BY l.operating_margin_pct DESC NULLS LAST;


-- ============================================================================
-- 3. Tier Comparison (large_cap vs. mid_cap on Latest Period)
-- ============================================================================

SELECT
    period_type,
    tier,
    COUNT(*) AS companies_count,
    ROUND(SUM(revenue_cr)::numeric, 2) AS total_revenue_cr,
    ROUND(SUM(net_income_cr)::numeric, 2) AS total_pat_cr,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY operating_margin_pct))::numeric, 2) AS median_opm_pct,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY cfo_to_pat_ratio))::numeric, 2) AS median_cfo_pat,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY debt_to_equity))::numeric, 2) AS median_de,
    ROUND((PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY receivable_days))::numeric, 1) AS median_dso_days
FROM v_latest_it_statements
GROUP BY period_type, tier
ORDER BY period_type, tier;


-- ============================================================================
-- 4. Latest Market Valuation Snapshot Joined to Latest Annual Fundamentals
-- ============================================================================

WITH latest_snap AS (
    SELECT DISTINCT ON (c.company_id)
        c.symbol,
        c.tier,
        s.as_of_date,
        s.current_price,
        s.market_cap_cr,
        s.trailing_pe,
        s.dividend_yield_pct
    FROM market_snapshots s
    JOIN companies c
        ON c.company_id = s.company_id
    ORDER BY c.company_id, s.as_of_date DESC
),
latest_ann AS (
    SELECT *
    FROM v_latest_it_statements
    WHERE period_type = 'annual'
)
SELECT
    snap.symbol,
    snap.tier,
    snap.as_of_date,
    snap.current_price,
    snap.market_cap_cr,
    ann.revenue_cr AS annual_rev_cr,
    ROUND((snap.market_cap_cr / NULLIF(ann.revenue_cr, 0))::numeric, 2) AS price_to_sales_x,
    snap.trailing_pe,
    snap.dividend_yield_pct,
    ann.operating_margin_pct,
    ann.cfo_to_pat_ratio
FROM latest_snap snap
LEFT JOIN latest_ann ann
    ON ann.symbol = snap.symbol
ORDER BY snap.market_cap_cr DESC NULLS LAST;


-- ============================================================================
-- 5. Data Completeness & Cash Flow Coverage Audit
-- ============================================================================

SELECT
    f.period_type,
    COUNT(*) AS total_rows,
    COUNT(f.revenue_cr) AS has_revenue,
    COUNT(f.operating_income_cr) AS has_op_inc,
    COUNT(f.net_income_cr) AS has_pat,
    COUNT(f.operating_cash_flow_cr) AS has_cfo,
    COUNT(f.capex_cr) AS has_capex,
    COUNT(f.receivables_cr) AS has_receivables,
    COUNT(f.total_debt_cr) AS has_debt
FROM financial_statements f
GROUP BY f.period_type
ORDER BY f.period_type;