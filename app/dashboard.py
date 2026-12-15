from __future__ import annotations

import os
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlparse

from dotenv import load_dotenv
import numpy as np
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"


def _load_env_file() -> None:
    """Load .env from project root if present."""
    env_path = PROJECT_ROOT / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=env_path, override=False)


def _get_db_conn_params() -> dict[str, str] | None:
    """Build connection parameters from DATABASE_URL, st.secrets, or PG*/POSTGRES_* env vars."""
    _load_env_file()

    db_url = os.getenv("DATABASE_URL", "").strip()
    if not db_url:
        try:
            if "DATABASE_URL" in st.secrets:
                db_url = str(st.secrets["DATABASE_URL"]).strip()
        except Exception:
            db_url = ""

    if db_url:
        parsed = urlparse(db_url)
        if parsed.hostname:
            return {
                "host": parsed.hostname,
                "port": str(parsed.port or 5432),
                "dbname": (parsed.path or "/postgres").lstrip("/") or "postgres",
                "user": unquote(parsed.username or ""),
                "password": unquote(parsed.password or ""),
            }

    host = (os.getenv("PGHOST") or os.getenv("POSTGRES_HOST") or "").strip()
    dbname = (os.getenv("PGDATABASE") or os.getenv("POSTGRES_DB") or "").strip()
    user = (os.getenv("PGUSER") or os.getenv("POSTGRES_USER") or "").strip()
    password = os.getenv("PGPASSWORD") or os.getenv("POSTGRES_PASSWORD") or ""
    port = (os.getenv("PGPORT") or os.getenv("POSTGRES_PORT") or "5432").strip()

    if host and dbname and user:
        return {
            "host": host,
            "port": port,
            "dbname": dbname,
            "user": user,
            "password": password,
        }

    return None


def _run_psql_query(sql: str) -> pd.DataFrame | None:
    """Execute a read-only SQL query via psql and return a DataFrame, or None on failure."""
    params = _get_db_conn_params()
    if not params:
        return None

    env = os.environ.copy()
    if params.get("password") is not None:
        env["PGPASSWORD"] = params["password"]
    if params.get("host") and "supabase.com" in params["host"]:
        env.setdefault("PGSSLMODE", "require")

    wrapped_sql = f"\\copy ({sql.strip().rstrip(';')}) TO STDOUT WITH (FORMAT CSV, HEADER TRUE)"
    cmd = [
        "psql",
        "-h",
        params["host"],
        "-p",
        params["port"],
        "-U",
        params["user"],
        "-d",
        params["dbname"],
        "-v",
        "ON_ERROR_STOP=1",
        "-q",
        "-c",
        wrapped_sql,
    ]

    try:
        proc = subprocess.run(
            cmd,
            env=env,
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        if proc.returncode != 0 or not proc.stdout.strip():
            return None
        from io import StringIO

        return pd.read_csv(StringIO(proc.stdout))
    except Exception:
        return None


def _load_csv_fallback(period_type: str) -> tuple[pd.DataFrame, str]:
    """Load latest processed peer snapshot CSV for the chosen period_type."""
    pattern = f"it_peer_snapshot_{period_type}_*.csv"
    matches = sorted(PROCESSED_DIR.glob(pattern))
    if not matches:
        matches = sorted(PROCESSED_DIR.glob("it_peer_snapshot_*.csv"))
    if not matches:
        return pd.DataFrame(), "No CSV snapshot found"

    latest_csv = matches[-1]
    return pd.read_csv(latest_csv), f"CSV Fallback ({latest_csv.name})"


@st.cache_data(ttl=120, show_spinner=False)
def load_earnings_data(period_type: str) -> tuple[pd.DataFrame, str]:
    """Load from PostgreSQL view v_it_earnings_ratios first, falling back to static CSV."""
    query = f"""
        SELECT *
        FROM v_it_earnings_ratios
        WHERE period_type = '{period_type}'
        ORDER BY symbol, period_end
    """
    df = _run_psql_query(query)
    if df is not None and not df.empty:
        return df, "PostgreSQL (v_it_earnings_ratios)"

    # Fallback if view doesn't filter period_type or returns empty
    df_all = _run_psql_query("SELECT * FROM v_it_earnings_ratios ORDER BY symbol, period_end")
    if df_all is not None and not df_all.empty:
        if "period_type" in df_all.columns:
            filtered = df_all[df_all["period_type"].astype(str).str.lower() == period_type.lower()]
            if not filtered.empty:
                return filtered, "PostgreSQL (v_it_earnings_ratios)"
        return df_all, "PostgreSQL (v_it_earnings_ratios)"

    return _load_csv_fallback(period_type)


@st.cache_data(ttl=120, show_spinner=False)
def load_valuation_join_data(period_type: str) -> pd.DataFrame:
    """Join statement ratios with the latest market_snapshots row per company."""
    query = f"""
        WITH latest_snapshots AS (
            SELECT DISTINCT ON (company_id)
                company_id,
                as_of_date,
                current_price,
                market_cap_cr,
                trailing_pe,
                dividend_yield_pct,
                source AS snapshot_source
            FROM market_snapshots
            ORDER BY company_id, as_of_date DESC, snapshot_id DESC
        )
        SELECT
            r.*,
            m.as_of_date,
            m.current_price,
            m.market_cap_cr,
            m.trailing_pe,
            m.dividend_yield_pct,
            m.snapshot_source
        FROM v_it_earnings_ratios r
        LEFT JOIN latest_snapshots m
            ON r.company_id = m.company_id
        WHERE r.period_type = '{period_type}'
        ORDER BY r.symbol, r.period_end DESC
    """
    df = _run_psql_query(query)
    return df if df is not None else pd.DataFrame()


def _latest_per_symbol(df: pd.DataFrame) -> pd.DataFrame:
    """Keep the most recent row per company symbol."""
    if df.empty or "symbol" not in df.columns:
        return df
    working = df.copy()
    if "period_end" in working.columns:
        working["_period_dt"] = pd.to_datetime(working["period_end"], errors="coerce")
        working = working.sort_values(["symbol", "_period_dt"]).drop(columns=["_period_dt"])
    return working.groupby("symbol", as_index=False).last()


def main() -> None:
    st.set_page_config(
        page_title="NSE IT Earnings Intelligence",
        page_icon="📊",
        layout="wide",
    )

    st.title("NSE IT Sector Earnings Intelligence")
    st.caption("Peer fundamentals, cash conversion, multi-period trends, and valuation warehouse")

    with st.sidebar:
        st.header("Controls & Connection")
        period_type = st.selectbox("Statement Frequency", options=["annual", "quarterly"], index=0)
        if st.button("Refresh Live Data"):
            st.cache_data.clear()
            st.rerun()

    df, source_label = load_earnings_data(period_type)

    with st.sidebar:
        st.info(f"**Data Source:** {source_label}")
        if df.empty:
            st.warning("No records available for the selected frequency.")
            return

        tiers = sorted(df["tier"].dropna().unique().tolist()) if "tier" in df.columns else []
        selected_tiers = st.multiselect("Peer Tier", options=tiers, default=tiers)

        symbols = sorted(df["symbol"].dropna().unique().tolist()) if "symbol" in df.columns else []
        selected_symbols = st.multiselect("Companies", options=symbols, default=symbols)

    filtered_df = df.copy()
    if selected_tiers and "tier" in filtered_df.columns:
        filtered_df = filtered_df[filtered_df["tier"].isin(selected_tiers)]
    if selected_symbols and "symbol" in filtered_df.columns:
        filtered_df = filtered_df[filtered_df["symbol"].isin(selected_symbols)]

    if filtered_df.empty:
        st.warning("No rows match the current filter selection.")
        return

    latest_df = _latest_per_symbol(filtered_df)

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Peer Snapshot",
            "Cash Conversion & Growth",
            "Company Deep-Dive",
            "SQL Valuation & Warehouse",
        ]
    )

    with tab1:
        st.subheader(f"Latest Peer Snapshot ({period_type.title()})")
        col1, col2, col3 = st.columns(3)
        col1.metric("Companies Covered", int(latest_df["symbol"].nunique()))
        if "operating_margin_pct" in latest_df.columns:
            col2.metric("Median OPM (%)", f"{np.nanmedian(latest_df['operating_margin_pct']):.2f}%")
        if "cfo_to_pat" in latest_df.columns:
            col3.metric("Median CFO / PAT", f"{np.nanmedian(latest_df['cfo_to_pat']):.2f}x")

        st.dataframe(latest_df, use_container_width=True, hide_index=True)

    with tab2:
        st.subheader("Cash Conversion & Profitability")
        numeric_cols = [
            c
            for c in [
                "symbol",
                "tier",
                "revenue_cr",
                "pat_cr",
                "cfo_cr",
                "fcf_cr",
                "operating_margin_pct",
                "cfo_to_pat",
                "fcf_to_pat",
                "debt_to_equity",
            ]
            if c in latest_df.columns
        ]
        st.dataframe(latest_df[numeric_cols], use_container_width=True, hide_index=True)

        if {"symbol", "cfo_to_pat"}.issubset(latest_df.columns):
            chart_df = latest_df.set_index("symbol")[["cfo_to_pat"]].dropna()
            if not chart_df.empty:
                st.bar_chart(chart_df)

    with tab3:
        st.subheader("Company Deep-Dive")
        chosen_symbol = st.selectbox(
            "Select Company",
            options=sorted(filtered_df["symbol"].dropna().unique().tolist()),
        )
        comp_df = filtered_df[filtered_df["symbol"] == chosen_symbol].copy()
        if "period_end" in comp_df.columns:
            comp_df = comp_df.sort_values("period_end")
        st.dataframe(comp_df, use_container_width=True, hide_index=True)

        if "period_end" in comp_df.columns and "revenue_cr" in comp_df.columns:
            trend_df = comp_df.set_index("period_end")[
                [col for col in ["revenue_cr", "pat_cr", "cfo_cr"] if col in comp_df.columns]
            ]
            if not trend_df.empty:
                st.line_chart(trend_df)

    with tab4:
        st.subheader("SQL Valuation & Warehouse")
        if not source_label.startswith("PostgreSQL"):
            st.info(
                "Live PostgreSQL connection is not active in this session, so `market_snapshots` join is unavailable. "
                "Configure `DATABASE_URL` in `.env` or Streamlit Secrets to query the live warehouse."
            )
        else:
            val_df = load_valuation_join_data(period_type)
            if val_df.empty:
                st.warning("Connected to PostgreSQL, but the valuation join returned no rows.")
            else:
                if selected_symbols and "symbol" in val_df.columns:
                    val_df = val_df[val_df["symbol"].isin(selected_symbols)]
                st.dataframe(_latest_per_symbol(val_df), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()