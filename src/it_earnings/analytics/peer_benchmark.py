# peer_benchmark.py
from __future__ import annotations

import numpy as np
import pandas as pd

HIGHER_IS_BETTER_COLS = [
    "operating_margin_pct",
    "net_margin_pct",
    "roe_pct",
    "cfo_to_pat_ratio",
    "fcf_to_pat_ratio",
    "revenue_yoy_pct",
    "pat_yoy_pct",
]

LOWER_IS_BETTER_COLS = [
    "debt_to_equity",
    "receivable_days",
]


def build_latest_peer_snapshot(metrics_df: pd.DataFrame) -> pd.DataFrame:
    """Extract latest period per company with sector medians and peer ranks."""
    if metrics_df.empty:
        return metrics_df.copy()

    df = metrics_df.copy()
    df["period_end"] = pd.to_datetime(df["period_end"])
    df = df.sort_values(["symbol", "period_end"])

    latest = df.groupby("symbol", as_index=False).last()

    for col in HIGHER_IS_BETTER_COLS + LOWER_IS_BETTER_COLS:
        if col not in latest.columns:
            continue
        median_val = latest[col].median(skipna=True)
        latest[f"{col}_sector_median"] = (
            round(float(median_val), 2) if pd.notna(median_val) else np.nan
        )

        if col in HIGHER_IS_BETTER_COLS:
            latest[f"{col}_rank"] = latest[col].rank(ascending=False, method="min")
        else:
            latest[f"{col}_rank"] = latest[col].rank(ascending=True, method="min")

    sort_cols = [c for c in ["operating_margin_pct", "revenue_cr"] if c in latest.columns]
    if sort_cols:
        latest = latest.sort_values(
            sort_cols,
            ascending=[False] * len(sort_cols),
            na_position="last",
        )
    return latest.reset_index(drop=True)


def project_linear_baseline(
    metrics_df: pd.DataFrame,
    metric_col: str = "revenue_cr",
    periods_ahead: int = 2,
) -> pd.DataFrame:
    """Fit a simple linear trend per company over available periods as a baseline reference."""
    if metrics_df.empty or metric_col not in metrics_df.columns or periods_ahead < 1:
        return pd.DataFrame()

    rows: list[dict[str, object]] = []
    df = metrics_df.copy()
    df["period_end"] = pd.to_datetime(df["period_end"])

    for symbol, grp in df.groupby("symbol"):
        sub = grp[["period_end", metric_col]].dropna().sort_values("period_end")
        if len(sub) < 3:
            continue

        x = np.arange(len(sub), dtype=float)
        y = sub[metric_col].to_numpy(dtype=float)
        slope, intercept = np.polyfit(x, y, deg=1)

        last_date = sub["period_end"].iloc[-1]
        diffs = sub["period_end"].diff().dropna().dt.days
        step_days = int(np.median(diffs)) if len(diffs) > 0 else 365
        step_days = step_days if step_days > 0 else 365

        for step in range(1, periods_ahead + 1):
            x_next = float(len(sub) - 1 + step)
            pred_val = round(float(intercept + slope * x_next), 2)
            pred_date = last_date + pd.Timedelta(days=step_days * step)
            rows.append(
                {
                    "symbol": symbol,
                    "horizon_step": step,
                    "projected_date": pred_date.date().isoformat(),
                    f"projected_{metric_col}": pred_val,
                    "slope_per_period": round(float(slope), 2),
                }
            )

    return pd.DataFrame(rows)