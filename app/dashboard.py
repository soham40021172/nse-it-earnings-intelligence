from __future__ import annotations

from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import unquote, urlparse

import altair as alt
from dotenv import load_dotenv
import numpy as np
import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
if SRC_DIR.exists() and str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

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


def _pick_col(df: pd.DataFrame, candidates: list[str]) -> str | None:
    """Return the first matching column name present in df."""
    for col in candidates:
        if col in df.columns:
            return col
    return None


def _enrich_cash_conversion(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, str | None]]:
    """Standardize and compute cash-conversion columns when available."""
    out = df.copy()

    pat_col = _pick_col(out, ["pat_cr", "net_income_cr", "pat"])
    cfo_col = _pick_col(out, ["cfo_cr", "operating_cash_flow_cr", "cfo"])
    fcf_col = _pick_col(out, ["fcf_cr", "free_cash_flow_cr", "fcf"])
    capex_col = _pick_col(out, ["capex_cr", "capital_expenditure_cr", "capex"])
    opm_col = _pick_col(out, ["operating_margin_pct", "opm_pct", "operating_margin"])

    for c in [pat_col, cfo_col, fcf_col, capex_col, opm_col]:
        if c:
            out[c] = pd.to_numeric(out[c], errors="coerce")

    if fcf_col is None and cfo_col and capex_col:
        out["fcf_cr"] = out[cfo_col] - out[capex_col].abs()
        fcf_col = "fcf_cr"

    cfo_to_pat_col = _pick_col(out, ["cfo_to_pat", "cfo_pat_ratio", "cash_conversion_ratio"])
    if cfo_to_pat_col:
        out[cfo_to_pat_col] = pd.to_numeric(out[cfo_to_pat_col], errors="coerce")
    elif cfo_col and pat_col:
        out["cfo_to_pat"] = np.where(
            out[pat_col].notna() & (out[pat_col] != 0),
            out[cfo_col] / out[pat_col],
            np.nan,
        )
        cfo_to_pat_col = "cfo_to_pat"

    fcf_to_pat_col = _pick_col(out, ["fcf_to_pat", "fcf_pat_ratio"])
    if fcf_to_pat_col:
        out[fcf_to_pat_col] = pd.to_numeric(out[fcf_to_pat_col], errors="coerce")
    elif fcf_col and pat_col:
        out["fcf_to_pat"] = np.where(
            out[pat_col].notna() & (out[pat_col] != 0),
            out[fcf_col] / out[pat_col],
            np.nan,
        )
        fcf_to_pat_col = "fcf_to_pat"

    return out, {
        "pat": pat_col,
        "cfo": cfo_col,
        "fcf": fcf_col,
        "opm": opm_col,
        "cfo_to_pat": cfo_to_pat_col,
        "fcf_to_pat": fcf_to_pat_col,
    }


def _render_executive_framing(is_live_db: bool) -> None:
    """Compact Purpose / Problem / Solution strip at the top of the dashboard."""
    mode_text = (
        "Live multi-period PostgreSQL warehouse (Supabase) with static CSV fallback."
        if is_live_db
        else "Static peer CSV fallback active; connect Supabase PostgreSQL for live multi-period depth."
    )
    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**Purpose**")
        st.caption("Benchmark earnings quality and cash conversion across 10 NSE IT peers.")
    with c2:
        st.markdown("**Problem**")
        st.caption("Accounting profit (PAT) can look healthy even when cash flow lags or capex absorbs cash.")
    with c3:
        st.markdown("**Solution**")
        st.caption(f"Compare CFO/PAT, FCF/PAT, and raw ₹ Cr flows side by side. {mode_text}")


def _render_question_kpis(latest_df: pd.DataFrame, cols: dict[str, str | None]) -> None:
    """Surface core cash-conversion answers as scannable KPI cards."""
    ratio_col = cols["cfo_to_pat"] or cols["fcf_to_pat"]
    fcf_ratio_col = cols["fcf_to_pat"]

    if latest_df.empty or not ratio_col or ratio_col not in latest_df.columns:
        return

    valid = latest_df.dropna(subset=[ratio_col]).copy()
    if valid.empty:
        return

    median_val = float(np.nanmedian(valid[ratio_col]))
    parity_count = int((valid[ratio_col] >= 1.0).sum())
    total_count = int(valid["symbol"].nunique())

    ranked = valid.sort_values(ratio_col, ascending=False)
    top_row = ranked.iloc[0]
    bot_row = ranked.iloc[-1]

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(
        "Q1: Peer Median Conversion",
        f"{median_val:.2f}x",
        help="Median CFO/PAT across selected peers (1.00x = full cash parity)",
    )
    k2.metric(
        "Q2: Peers ≥ 1.00x Parity",
        f"{parity_count}/{total_count}",
        help="Count of selected companies converting profit to cash at >= 1.00x",
    )
    k3.metric(
        "Q3: Highest Converter",
        f"{top_row['symbol']}",
        f"{float(top_row[ratio_col]):.2f}x",
    )
    k4.metric(
        "Q4: Lowest Converter",
        f"{bot_row['symbol']}",
        f"{float(bot_row[ratio_col]):.2f}x",
    )

    if fcf_ratio_col and fcf_ratio_col in valid.columns:
        fcf_valid = valid.dropna(subset=[fcf_ratio_col]).copy()
        if not fcf_valid.empty:
            fcf_valid["_drag"] = fcf_valid[ratio_col] - fcf_valid[fcf_ratio_col]
            drag_row = fcf_valid.sort_values("_drag", ascending=False).iloc[0]
            k5.metric(
                "Q5: Widest FCF Drag",
                f"{drag_row['symbol']}",
                f"-{float(drag_row['_drag']):.2f}x vs CFO/PAT",
            )


def _render_compact_takeaways(
    latest_df: pd.DataFrame,
    cols: dict[str, str | None],
    is_live_db: bool,
) -> None:
    """Short takeaway line + collapsible analytical sub-questions."""
    ratio_col = cols["cfo_to_pat"] or cols["fcf_to_pat"]
    if latest_df.empty or not ratio_col or ratio_col not in latest_df.columns:
        return

    valid = latest_df.dropna(subset=[ratio_col]).copy()
    if valid.empty:
        return

    med_val = float(np.nanmedian(valid[ratio_col]))
    top_sym = str(valid.sort_values(ratio_col, ascending=False).iloc[0]["symbol"])
    bot_sym = str(valid.sort_values(ratio_col, ascending=True).iloc[0]["symbol"])

    spread_part = ""
    fcf_ratio_col = cols["fcf_to_pat"]
    if fcf_ratio_col and fcf_ratio_col in valid.columns:
        fcf_med = float(np.nanmedian(valid[fcf_ratio_col].dropna()))
        spread_part = f" Median FCF/PAT sits at **{fcf_med:.2f}x**, reflecting capex/working-capital differences."

    history_part = (
        " Use **Company Deep-Dive** to verify multi-period consistency."
        if is_live_db
        else " Live DB not active; historical multi-period view requires PostgreSQL."
    )

    st.info(
        f"**Conclusion & Answer:** Peers center around **{med_val:.2f}x** cash conversion, led by **{top_sym}** "
        f"and trailed by **{bot_sym}**.{spread_part}{history_part}"
    )

    with st.expander("Analytical Sub-Questions & Methodology Notes"):
        st.markdown(
            "* **Operating Conversion (`CFO/PAT`):** Measures how much operating cash flow is generated per ₹1 of net profit.\n"
            "* **Free Cash Conversion (`FCF/PAT`):** Shows cash remaining after capital expenditure; a wide gap signals capex drag.\n"
            "* **Profit vs. Cash Context (₹ Cr):** Always check raw `PAT`, `CFO`, and `FCF` alongside ratios when profits are small or volatile.\n"
            "* **Period Durability:** Compare single-period snapshots against multi-period trends in **Company Deep-Dive**."
        )


def _ratio_bar_chart(df: pd.DataFrame, ratio_col: str) -> alt.Chart:
    """Clean horizontal bar chart with a 1.0x parity reference line."""
    chart_df = (
        df[["symbol", ratio_col]]
        .dropna(subset=[ratio_col])
        .sort_values(ratio_col, ascending=False)
    )
    bars = (
        alt.Chart(chart_df)
        .mark_bar(cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
        .encode(
            x=alt.X(f"{ratio_col}:Q", title=ratio_col.upper()),
            y=alt.Y("symbol:N", sort="-x", title=None),
            tooltip=["symbol", alt.Tooltip(f"{ratio_col}:Q", format=".2f")],
        )
    )
    parity = alt.Chart(pd.DataFrame({"x": [1.0]})).mark_rule(strokeDash=[4, 4]).encode(x="x:Q")
    return (bars + parity).properties(height=340)


def _grouped_flows_chart(df: pd.DataFrame, flow_cols: list[str]) -> alt.Chart:
    """Side-by-side (non-stacked) comparison of PAT, CFO, and FCF in ₹ Cr."""
    melted = df.melt(
        id_vars=["symbol"],
        value_vars=flow_cols,
        var_name="metric",
        value_name="amount_cr",
    ).dropna(subset=["amount_cr"])

    return (
        alt.Chart(melted)
        .mark_bar(cornerRadiusTopLeft=3, cornerRadiusTopRight=3)
        .encode(
            x=alt.X("symbol:N", title=None, axis=alt.Axis(labelAngle=-35)),
            y=alt.Y("amount_cr:Q", title="₹ Crores"),
            color=alt.Color("metric:N", title="Flow"),
            xOffset="metric:N",
            tooltip=["symbol", "metric", alt.Tooltip("amount_cr:Q", format=",.1f")],
        )
        .properties(height=340)
    )


def main() -> None:
    st.set_page_config(
        page_title="NSE IT Earnings Intelligence",
        page_icon="📊",
        layout="wide",
    )

    st.title("NSE IT Sector Earnings Intelligence")
    st.caption("Cash conversion focus • Peer fundamentals • Multi-period warehouse • Valuation")

    with st.sidebar:
        st.header("Controls & Connection")
        period_type = st.selectbox("Statement Frequency", options=["annual", "quarterly"], index=0)
        if st.button("Refresh Live Data"):
            st.cache_data.clear()
            st.rerun()

    raw_df, source_label = load_earnings_data(period_type)
    is_live_db = source_label.startswith("PostgreSQL")
    df, cols = _enrich_cash_conversion(raw_df)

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

    _render_executive_framing(is_live_db=is_live_db)
    st.divider()

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "Cash Conversion",
            "Peer Snapshot",
            "Company Deep-Dive",
            "SQL Valuation & Warehouse",
        ]
    )

    with tab1:
        _render_question_kpis(latest_df, cols)
        st.markdown("")
        _render_compact_takeaways(latest_df, cols, is_live_db=is_live_db)

        ratio_options = [c for c in [cols["cfo_to_pat"], cols["fcf_to_pat"]] if c and c in latest_df.columns]
        flow_cols = [c for c in [cols["pat"], cols["cfo"], cols["fcf"]] if c and c in latest_df.columns]

        left, right = st.columns([1, 1.35])
        with left:
            st.markdown("#### Conversion Ranking (vs. 1.0x Parity)")
            if ratio_options:
                chosen_ratio = st.selectbox(
                    "Conversion Ratio",
                    options=ratio_options,
                    index=0,
                    key="cash_conv_ratio_select",
                )
                st.altair_chart(_ratio_bar_chart(latest_df, chosen_ratio), width="stretch")
            else:
                st.info("No cash conversion ratio column found.")

        with right:
            st.markdown("#### Profit vs. Operating & Free Cash Flow (₹ Cr)")
            if flow_cols:
                st.altair_chart(_grouped_flows_chart(latest_df, flow_cols), width="stretch")
            else:
                st.info("No PAT / CFO / FCF columns found.")

        table_cols = [
            c
            for c in [
                "symbol",
                "tier",
                cols["pat"],
                cols["cfo"],
                cols["fcf"],
                cols["cfo_to_pat"],
                cols["fcf_to_pat"],
                cols["opm"],
            ]
            if c and c in latest_df.columns
        ]
        with st.expander("Supporting Cash-Conversion Data Table"):
            st.dataframe(latest_df[table_cols], width="stretch", hide_index=True)

    with tab2:
        st.subheader(f"Latest Peer Snapshot ({period_type.title()})")
        c1, c2, c3 = st.columns(3)
        c1.metric("Companies Covered", int(latest_df["symbol"].nunique()))
        if cols["opm"] and cols["opm"] in latest_df.columns:
            c2.metric("Median OPM (%)", f"{np.nanmedian(latest_df[cols['opm']]):.2f}%")
        ratio_metric = cols["cfo_to_pat"] or cols["fcf_to_pat"]
        if ratio_metric and ratio_metric in latest_df.columns:
            c3.metric(f"Median {ratio_metric.upper()}", f"{np.nanmedian(latest_df[ratio_metric]):.2f}x")

        st.dataframe(latest_df, width="stretch", hide_index=True)

    with tab3:
        st.subheader("Company Deep-Dive")
        chosen_symbol = st.selectbox(
            "Select Company",
            options=sorted(filtered_df["symbol"].dropna().unique().tolist()),
        )
        comp_df = filtered_df[filtered_df["symbol"] == chosen_symbol].copy()
        if "period_end" in comp_df.columns:
            comp_df = comp_df.sort_values("period_end")

        if "period_end" in comp_df.columns:
            trend_candidates = [
                c for c in [cols["pat"], cols["cfo"], cols["fcf"], "revenue_cr"] if c and c in comp_df.columns
            ]
            if trend_candidates:
                st.markdown("#### Cash & Earnings Trajectory (₹ Cr)")
                st.line_chart(comp_df.set_index("period_end")[trend_candidates], height=260)

            ratio_trend_candidates = [
                c for c in [cols["cfo_to_pat"], cols["fcf_to_pat"]] if c and c in comp_df.columns
            ]
            if ratio_trend_candidates:
                st.markdown("#### Cash Conversion Ratio Over Time")
                st.line_chart(comp_df.set_index("period_end")[ratio_trend_candidates], height=220)

        with st.expander("Historical Statement & Ratio Rows"):
            st.dataframe(comp_df, width="stretch", hide_index=True)

    with tab4:
        st.subheader("SQL Valuation & Warehouse")
        if not is_live_db:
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
                st.dataframe(_latest_per_symbol(val_df), width="stretch", hide_index=True)


if __name__ == "__main__":
    main()