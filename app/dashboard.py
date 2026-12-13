from __future__ import annotations

from io import StringIO
import os
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlparse

import numpy as np
import pandas as pd
import streamlit as st

ROOT_DIR = Path(__file__).resolve().parent.parent
PROCESSED_DIR = ROOT_DIR / "data" / "processed"
ENV_PATH = ROOT_DIR / ".env"


def _load_env_file() -> None:
    """Load .env into os.environ without overriding already-set variables."""
    if not ENV_PATH.exists():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(ENV_PATH, override=False)
        return
    except ImportError:
        pass

    for raw_line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


def _get_db_conn_params() -> dict[str, str] | None:
    """Build connection parameters from DATABASE_URL or PG*/POSTGRES_* env vars."""
    _load_env_file()

    db_url = os.getenv("DATABASE_URL", "").strip()
    if db_url:
        normalized_url = db_url.replace("postgresql+psycopg2://", "postgresql://", 1)
        parsed = urlparse(normalized_url)
        dbname = (parsed.path or "").lstrip("/")
        if dbname:
            params: dict[str, str] = {"dbname": unquote(dbname)}
            if parsed.hostname:
                params["host"] = parsed.hostname
            if parsed.port:
                params["port"] = str(parsed.port)
            if parsed.username:
                params["user"] = unquote(parsed.username)
            if parsed.password is not None:
                params["password"] = unquote(parsed.password)
            return params

    dbname = (os.getenv("PGDATABASE") or os.getenv("POSTGRES_DB") or "").strip()
    if not dbname:
        return None

    params = {"dbname": dbname}
    if os.getenv("PGHOST"):
        params["host"] = os.environ["PGHOST"]
    if os.getenv("PGPORT"):
        params["port"] = os.environ["PGPORT"]
    user = os.getenv("PGUSER") or os.getenv("POSTGRES_USER")
    if user:
        params["user"] = user
    password = os.getenv("PGPASSWORD") or os.getenv("POSTGRES_PASSWORD")
    if password is not None:
        params["password"] = password
    return params


def _run_psql_query(sql: str, timeout: int = 15) -> tuple[pd.DataFrame | None, str | None]:
    """Execute a SELECT query via psql and return (DataFrame, error_message)."""
    params = _get_db_conn_params()
    if not params:
        return None, "Database connection parameters not found in environment or .env."

    cmd = ["psql", "-d", params["dbname"], "-A", "-t", "-c", f"\\copy ({sql}) TO STDOUT WITH CSV HEADER"]
    if params.get("host"):
        cmd[1:1] = ["-h", params["host"]]
    if params.get("port"):
        cmd[1:1] = ["-p", params["port"]]
    if params.get("user"):
        cmd[1:1] = ["-U", params["user"]]

    env = os.environ.copy()
    if params.get("password") is not None:
        env["PGPASSWORD"] = params["password"]

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=timeout, check=True)
        if not proc.stdout.strip():
            return pd.DataFrame(), None
        return pd.read_csv(StringIO(proc.stdout)), None
    except subprocess.CalledProcessError as exc:
        err = (exc.stderr or str(exc)).strip()
        return None, err
    except Exception as exc:
        return None, str(exc)


def _load_from_psql() -> pd.DataFrame | None:
    """Query v_it_earnings_ratios via psql if DB connection config is available."""
    sql = """
    SELECT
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
    ORDER BY symbol, period_type, period_end
    """
    df, _ = _run_psql_query(sql)
    if df is None or df.empty:
        return None
    df["period_end"] = pd.to_datetime(df["period_end"])
    return df


def _load_sql_valuation_snapshot(period_type: str) -> tuple[pd.DataFrame | None, str | None]:
    """Query latest market_snapshots joined with latest statement metrics for a period_type."""
    safe_period = "quarterly" if period_type == "quarterly" else "annual"
    sql = f"""
    WITH latest_snap AS (
        SELECT DISTINCT ON (s.company_id)
            s.company_id,
            s.as_of_date,
            s.current_price,
            s.market_cap_cr,
            s.trailing_pe,
            s.dividend_yield_pct
        FROM market_snapshots s
        ORDER BY s.company_id, s.as_of_date DESC
    ),
    latest_stmt AS (
        SELECT DISTINCT ON (r.symbol)
            r.symbol,
            r.tier,
            r.period_end,
            r.revenue_cr,
            r.net_income_cr,
            r.operating_margin_pct,
            r.cfo_to_pat_ratio,
            r.fcf_to_pat_ratio,
            r.debt_to_equity
        FROM v_it_earnings_ratios r
        WHERE r.period_type = '{safe_period}'
        ORDER BY r.symbol, r.period_end DESC
    )
    SELECT
        c.symbol,
        c.tier,
        ls.as_of_date,
        ls.current_price,
        ls.market_cap_cr,
        ROUND((ls.market_cap_cr / NULLIF(st.revenue_cr, 0))::numeric, 2) AS price_to_sales_x,
        ls.trailing_pe,
        ls.dividend_yield_pct,
        st.period_end AS stmt_period_end,
        st.operating_margin_pct,
        st.cfo_to_pat_ratio,
        st.fcf_to_pat_ratio,
        st.debt_to_equity
    FROM companies c
    LEFT JOIN latest_snap ls ON ls.company_id = c.company_id
    LEFT JOIN latest_stmt st ON st.symbol = c.symbol
    ORDER BY ls.market_cap_cr DESC NULLS LAST, c.symbol
    """
    return _run_psql_query(sql)


def _load_latest_processed_csv(period_type: str) -> pd.DataFrame:
    """Fallback loader reading the newest matching snapshot CSV from data/processed."""
    pattern = f"it_peer_snapshot_{period_type}_*.csv"
    matches = sorted(PROCESSED_DIR.glob(pattern))
    if not matches:
        return pd.DataFrame()
    df = pd.read_csv(matches[-1])
    df["period_end"] = pd.to_datetime(df["period_end"])
    if "period_type" not in df.columns:
        df["period_type"] = period_type
    return df


def _format_period_labels(dt_series: pd.Series, period_type: str) -> pd.Series:
    """Create readable period labels for charts and tables."""
    dt = pd.to_datetime(dt_series)
    if period_type == "annual":
        fy_year = dt.apply(lambda d: (d.year + 1) if d.month >= 10 else d.year)
        return fy_year.apply(lambda y: f"FY{str(y)[-2:]}")
    return dt.dt.strftime("%Y-%m-%d")


@st.cache_data(ttl=120)
def load_earnings_data(period_type: str) -> tuple[pd.DataFrame, str]:
    db_df = _load_from_psql()
    if db_df is not None and not db_df.empty:
        filtered = db_df[db_df["period_type"] == period_type].copy()
        if not filtered.empty:
            return filtered, "PostgreSQL (v_it_earnings_ratios)"

    csv_df = _load_latest_processed_csv(period_type)
    return csv_df, "Local Processed CSV"


def main() -> None:
    st.set_page_config(
        page_title="NSE IT Sector Earnings & Cash Conversion",
        layout="wide",
    )
    st.title("NSE IT Sector Earnings & Cash Conversion")
    st.caption("Growth, operating profitability, cash conversion (CFO/PAT & FCF/PAT), and balance sheet discipline.")

    with st.sidebar:
        st.header("Filters")
        period_type = st.selectbox("Period Type", options=["annual", "quarterly"], index=0)
        tier_filter = st.selectbox("Tier", options=["all", "large_cap", "mid_cap"], index=0)

    df, source_label = load_earnings_data(period_type)
    st.sidebar.info(f"Data source: {source_label}")

    if df.empty:
        st.warning(f"No {period_type} data found in PostgreSQL or data/processed. Run ingestion/analysis first.")
        return

    if tier_filter != "all" and "tier" in df.columns:
        df = df[df["tier"] == tier_filter].copy()

    if df.empty:
        st.warning("No records match the selected filters.")
        return

    symbols = sorted(df["symbol"].dropna().unique().tolist())
    selected_symbols = st.sidebar.multiselect("Companies", options=symbols, default=symbols)
    if selected_symbols:
        df = df[df["symbol"].isin(selected_symbols)].copy()

    latest_df = (
        df.sort_values(["symbol", "period_end"])
        .groupby("symbol", as_index=False)
        .last()
        .sort_values("operating_margin_pct", ascending=False, na_position="last")
        .reset_index(drop=True)
    )

    c1, c2, c3, c4 = st.columns(4)
    med_opm = latest_df["operating_margin_pct"].median(skipna=True)
    med_cfo_pat = latest_df["cfo_to_pat_ratio"].median(skipna=True)
    med_fcf_pat = latest_df["fcf_to_pat_ratio"].median(skipna=True) if "fcf_to_pat_ratio" in latest_df.columns else np.nan
    med_de = latest_df["debt_to_equity"].median(skipna=True)

    c1.metric("Median OPM (%)", f"{med_opm:.2f}%" if pd.notna(med_opm) else "-")
    c2.metric("Median CFO / PAT", f"{med_cfo_pat:.2f}x" if pd.notna(med_cfo_pat) else "-")
    c3.metric("Median FCF / PAT", f"{med_fcf_pat:.2f}x" if pd.notna(med_fcf_pat) else "-")
    c4.metric("Median Debt / Equity", f"{med_de:.2f}x" if pd.notna(med_de) else "-")

    tab_peer, tab_cash, tab_deep, tab_sql = st.tabs(
        ["Peer Snapshot", "Cash Conversion & Growth", "Company Deep-Dive", "SQL Valuation & Warehouse"]
    )

    with tab_peer:
        st.subheader(f"Latest {period_type.title()} Peer Snapshot")
        display_cols = [
            c
            for c in [
                "symbol",
                "tier",
                "period_end",
                "revenue_cr",
                "net_income_cr",
                "operating_margin_pct",
                "net_margin_pct",
                "revenue_yoy_pct",
                "pat_yoy_pct",
                "cfo_to_pat_ratio",
                "fcf_to_pat_ratio",
                "debt_to_equity",
                "receivable_days",
            ]
            if c in latest_df.columns
        ]
        snap_view = latest_df[display_cols].copy()
        snap_view["period_end"] = pd.to_datetime(snap_view["period_end"]).dt.strftime("%Y-%m-%d")
        st.dataframe(snap_view, use_container_width=True, hide_index=True)

    with tab_cash:
        st.subheader("Operating Margin (%) vs. Cash Conversion (CFO / PAT)")
        chart_df = latest_df.set_index("symbol")[
            [c for c in ["operating_margin_pct", "cfo_to_pat_ratio"] if c in latest_df.columns]
        ]
        st.bar_chart(chart_df)

        if "revenue_yoy_pct" in latest_df.columns and "pat_yoy_pct" in latest_df.columns:
            st.subheader("YoY Growth (%) — Revenue vs. Net Income")
            growth_df = latest_df.set_index("symbol")[["revenue_yoy_pct", "pat_yoy_pct"]]
            st.bar_chart(growth_df)

    with tab_deep:
        focus_sym = st.selectbox("Select Company", options=symbols)
        comp_df = df[df["symbol"] == focus_sym].sort_values("period_end").copy()
        comp_df["period_label"] = _format_period_labels(comp_df["period_end"], period_type)

        st.markdown(f"### {focus_sym} — Multi-Period Trend ({period_type.title()})")
        trend_cols = [c for c in ["revenue_cr", "net_income_cr", "free_cash_flow_cr"] if c in comp_df.columns]
        if trend_cols:
            st.line_chart(comp_df.set_index("period_label")[trend_cols])

        margin_cols = [c for c in ["operating_margin_pct", "net_margin_pct"] if c in comp_df.columns]
        if margin_cols:
            st.line_chart(comp_df.set_index("period_label")[margin_cols])

        detail_cols = [
            c
            for c in [
                "period_label",
                "revenue_cr",
                "operating_income_cr",
                "net_income_cr",
                "operating_cash_flow_cr",
                "capex_cr",
                "free_cash_flow_cr",
                "operating_margin_pct",
                "cfo_to_pat_ratio",
                "debt_to_equity",
                "receivable_days",
                "revenue_yoy_pct",
                "pat_yoy_pct",
            ]
            if c in comp_df.columns
        ]
        st.dataframe(
            comp_df[detail_cols].sort_values("period_label", ascending=False),
            use_container_width=True,
            hide_index=True,
        )

    with tab_sql:
        st.subheader("PostgreSQL Valuation & Warehouse Snapshot")
        val_df, val_err = _load_sql_valuation_snapshot(period_type)
        if val_err:
            st.info(
                "Live PostgreSQL valuation join is disabled in this cloud CSV demo. "
                "Run locally with PostgreSQL (`DATABASE_URL` in `.env`) to query live `market_snapshots` and `v_it_earnings_ratios`."
            )
        elif val_df is None or val_df.empty:
            st.info(
                "Running in CSV snapshot mode (`data/processed/`). "
                "Connect PostgreSQL locally (`DATABASE_URL` in `.env`) to view live valuation joins (`market_snapshots` + `v_it_earnings_ratios`)."
            )
        else:
            if tier_filter != "all" and "tier" in val_df.columns:
                val_df = val_df[val_df["tier"] == tier_filter].copy()
            if selected_symbols and "symbol" in val_df.columns:
                val_df = val_df[val_df["symbol"].isin(selected_symbols)].copy()
            st.dataframe(val_df, use_container_width=True, hide_index=True)

if __name__ == "__main__":
    main()