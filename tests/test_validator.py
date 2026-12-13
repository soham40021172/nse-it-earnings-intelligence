from datetime import date

from it_earnings.ingest.validator import validate_financial_rows, validate_market_snapshot


def test_validate_financial_rows_cleans_and_normalizes_capex() -> None:
    rows = [
        {
            "symbol": "TCS",
            "period_end": "2025-03-31",
            "period_type": "annual",
            "source": "yfinance",
            "revenue_cr": 255324.0,
            "operating_income_cr": 62000.0,
            "net_income_cr": 48553.0,
            "operating_cash_flow_cr": 51000.0,
            "capex_cr": -3200.0,
            "total_debt_cr": 0.0,
        }
    ]
    valid, rejected = validate_financial_rows(rows)
    assert len(rejected) == 0
    assert len(valid) == 1
    assert valid[0]["capex_cr"] == 3200.0
    assert valid[0]["period_end"] == date(2025, 3, 31)


def test_validate_financial_rows_rejects_missing_revenue_and_pat() -> None:
    rows = [
        {
            "symbol": "INFY",
            "period_end": "2025-03-31",
            "period_type": "annual",
            "revenue_cr": None,
            "net_income_cr": None,
        }
    ]
    valid, rejected = validate_financial_rows(rows)
    assert len(valid) == 0
    assert len(rejected) == 1


def test_validate_market_snapshot_rejects_non_positive_price() -> None:
    bad_snap = {
        "symbol": "WIPRO",
        "as_of_date": "2025-05-01",
        "current_price": -10.0,
        "market_cap_cr": 150000.0,
    }
    assert validate_market_snapshot(bad_snap) is None