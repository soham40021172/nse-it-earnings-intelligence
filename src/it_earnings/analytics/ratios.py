from __future__ import annotations

import numpy as np
import pandas as pd


def _safe_divide(numerator: pd.Series, denominator: pd.Series) -> pd.Series:
    denom_clean = denominator.replace({0: np.nan, 0.0: np.nan})
    return numerator / denom_clean


def _guarded_pct_change(
    series: pd.Series,
    period_dates: pd.Series,
    periods: int,
    max_expected_days: int,
) -> pd.Series:
    """Compute percentage change only when the elapsed calendar gap is within expected bounds."""
    pct = series.pct_change(periods=periods)
    elapsed_days = (period_dates - period_dates.shift(periods=periods)).dt.days
    valid_gap = elapsed_days.notna() & (elapsed_days > 0) & (elapsed_days <= max_expected_days)
    return pct.where(valid_gap, np.nan)


def compute_earnings_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """Compute profitability, earnings quality, leverage, efficiency, and growth metrics."""
    if df.empty:
        return df.copy()

    out = df.copy()
    out["period_end"] = pd.to_datetime(out["period_end"])
    if "period_type" not in out.columns:
        out["period_type"] = "annual"

    out = out.sort_values(["symbol", "period_type", "period_end"]).reset_index(drop=True)

    # Profitability margins & returns (%)
    out["operating_margin_pct"] = (
        _safe_divide(out["operating_income_cr"], out["revenue_cr"]) * 100
    ).round(2)
    out["net_margin_pct"] = (
        _safe_divide(out["net_income_cr"], out["revenue_cr"]) * 100
    ).round(2)
    out["roe_pct"] = (
        _safe_divide(out["net_income_cr"], out["total_equity_cr"]) * 100
    ).round(2)
    out["roa_pct"] = (
        _safe_divide(out["net_income_cr"], out["total_assets_cr"]) * 100
    ).round(2)

    # Earnings quality & cash flow conversion
    out["free_cash_flow_cr"] = (out["operating_cash_flow_cr"] - out["capex_cr"]).round(2)
    out["cfo_to_pat_ratio"] = (
        _safe_divide(out["operating_cash_flow_cr"], out["net_income_cr"])
    ).round(2)
    out["fcf_to_pat_ratio"] = (
        _safe_divide(out["free_cash_flow_cr"], out["net_income_cr"])
    ).round(2)

    # Solvency & working capital efficiency
    out["debt_to_equity"] = (
        _safe_divide(out["total_debt_cr"], out["total_equity_cr"])
    ).round(2)
    days_factor = pd.Series(
        np.where(out["period_type"] == "annual", 365.0, 91.25),
        index=out.index,
    )
    out["receivable_days"] = (
        _safe_divide(out["receivables_cr"], out["revenue_cr"]) * days_factor
    ).round(1)

    # Sequential and YoY growth (%) per (symbol, period_type)
    rev_prev = pd.Series(np.nan, index=out.index, dtype="float64")
    pat_prev = pd.Series(np.nan, index=out.index, dtype="float64")
    rev_yoy = pd.Series(np.nan, index=out.index, dtype="float64")
    pat_yoy = pd.Series(np.nan, index=out.index, dtype="float64")

    for (_, p_type), grp_df in out.groupby(["symbol", "period_type"], sort=False):
        idx = grp_df.index
        dates = grp_df["period_end"]
        is_annual = p_type == "annual"

        qoq_max_days = 420 if is_annual else 135
        yoy_periods = 1 if is_annual else 4
        yoy_max_days = 420 if is_annual else 410

        rev_prev.loc[idx] = _guarded_pct_change(grp_df["revenue_cr"], dates, 1, qoq_max_days)
        pat_prev.loc[idx] = _guarded_pct_change(grp_df["net_income_cr"], dates, 1, qoq_max_days)
        rev_yoy.loc[idx] = _guarded_pct_change(grp_df["revenue_cr"], dates, yoy_periods, yoy_max_days)
        pat_yoy.loc[idx] = _guarded_pct_change(grp_df["net_income_cr"], dates, yoy_periods, yoy_max_days)

    out["revenue_prev_pct"] = (rev_prev * 100).round(2)
    out["pat_prev_pct"] = (pat_prev * 100).round(2)
    out["revenue_yoy_pct"] = (rev_yoy * 100).round(2)
    out["pat_yoy_pct"] = (pat_yoy * 100).round(2)

    return out