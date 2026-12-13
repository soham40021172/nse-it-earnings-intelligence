import pandas as pd

from it_earnings.analytics.ratios import compute_earnings_metrics


def test_compute_earnings_metrics_handles_zero_equity_and_computes_fcf() -> None:
    df = pd.DataFrame(
        [
            {
                "symbol": "TCS",
                "period_end": "2024-03-31",
                "period_type": "annual",
                "revenue_cr": 240000.0,
                "operating_income_cr": 60000.0,
                "net_income_cr": 45000.0,
                "operating_cash_flow_cr": 48000.0,
                "capex_cr": 3000.0,
                "total_assets_cr": 140000.0,
                "total_equity_cr": 90000.0,
                "total_debt_cr": 0.0,
                "receivables_cr": 40000.0,
            },
            {
                "symbol": "TCS",
                "period_end": "2025-03-31",
                "period_type": "annual",
                "revenue_cr": 255000.0,
                "operating_income_cr": 63750.0,
                "net_income_cr": 48500.0,
                "operating_cash_flow_cr": 52000.0,
                "capex_cr": 3500.0,
                "total_assets_cr": 150000.0,
                "total_equity_cr": 0.0,  # Zero denominator guard check
                "total_debt_cr": 0.0,
                "receivables_cr": 42000.0,
            },
        ]
    )

    out = compute_earnings_metrics(df)
    prior = out.iloc[0]
    latest = out.iloc[-1]

    assert prior["debt_to_equity"] == 0.0
    assert latest["operating_margin_pct"] == 25.0
    assert latest["free_cash_flow_cr"] == 48500.0
    assert pd.isna(latest["roe_pct"])
    assert pd.isna(latest["debt_to_equity"])
    assert round(latest["revenue_yoy_pct"], 2) == 6.25