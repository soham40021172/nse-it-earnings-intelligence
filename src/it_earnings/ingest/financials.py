from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
from typing import Any

from loguru import logger
import pandas as pd
import yfinance as yf

CRORE_DIVISOR = 1e7
DEFAULT_USD_TO_INR_RATE = 85.0
USD_STATEMENT_SYMBOLS: set[str] = {"INFY"}

LINE_ITEM_MAP: dict[str, list[str]] = {
    "revenue_cr": ["Total Revenue", "Operating Revenue"],
    "operating_income_cr": ["Operating Income", "EBIT"],
    "net_income_cr": ["Net Income", "Net Income Common Stockholders"],
    "operating_cash_flow_cr": ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"],
    "capex_cr": ["Capital Expenditure"],
    "total_assets_cr": ["Total Assets"],
    "total_equity_cr": ["Stockholders Equity", "Total Equity Gross Minority Interest"],
    "total_debt_cr": ["Total Debt"],
    "receivables_cr": ["Receivables", "Accounts Receivable", "Net Receivables"],
}


def _resolve_fx_multiplier(
    symbol: str,
    statement_currency: str | None,
    usd_to_inr_rate: float,
) -> tuple[str, float]:
    sym = symbol.strip().upper()
    curr = (statement_currency or "INR").strip().upper()
    if sym not in USD_STATEMENT_SYMBOLS or curr == "INR":
        return "INR", 1.0
    if curr == "USD":
        return "USD", float(usd_to_inr_rate)
    logger.warning(
        "Unrecognized statement currency '{curr}' for {sym}; defaulting to 1.0x INR scale",
        curr=curr,
        sym=sym,
    )
    return "INR", 1.0


def _extract_value(
    row_series: pd.Series,
    candidate_keys: list[str],
    fx_multiplier: float = 1.0,
) -> float | None:
    for key in candidate_keys:
        if key in row_series.index and pd.notna(row_series[key]):
            raw_inr = float(row_series[key]) * fx_multiplier
            return round(raw_inr / CRORE_DIVISOR, 2)
    return None


def _normalize_dividend_yield_pct(raw_val: Any) -> float | None:
    """Normalize dividend yield into percentage points (e.g., 3.12 for 3.12%)."""
    if raw_val is None or pd.isna(raw_val):
        return None
    val = float(raw_val)
    if val < 0:
        return None
    pct = val if val > 1.0 else val * 100.0
    return round(pct, 2)


def _normalize_statement_df(
    df: pd.DataFrame,
    symbol: str,
    period_type: str,
    fx_multiplier: float = 1.0,
    source: str = "yfinance",
) -> list[dict[str, Any]]:
    if df is None or df.empty:
        return []

    records: list[dict[str, Any]] = []
    for col_dt in df.columns:
        period_end = pd.to_datetime(col_dt).date()
        col_series = df[col_dt]
        record: dict[str, Any] = {
            "symbol": symbol,
            "period_end": period_end.isoformat(),
            "period_type": period_type,
            "source": source,
        }
        for target_col, keys in LINE_ITEM_MAP.items():
            record[target_col] = _extract_value(col_series, keys, fx_multiplier=fx_multiplier)
        records.append(record)
    return records


def fetch_and_cache_ticker(
    symbol: str,
    yf_ticker: str,
    raw_dir: Path,
    run_date: date | None = None,
    usd_to_inr_rate: float = DEFAULT_USD_TO_INR_RATE,
) -> dict[str, Any]:
    """Fetch statements & snapshot for one NSE ticker, cache raw JSON, and return normalized rows."""
    target_date = run_date or datetime.now(timezone.utc).date()
    ticker_dir = raw_dir / symbol
    ticker_dir.mkdir(parents=True, exist_ok=True)
    cache_path = ticker_dir / f"{target_date.isoformat()}.json"

    logger.info("Fetching yfinance data for {sym} ({tkr})", sym=symbol, tkr=yf_ticker)
    tkr = yf.Ticker(yf_ticker)
    info = tkr.info or {}

    raw_currency = info.get("financialCurrency") or info.get("currency") or "INR"
    statement_currency, fx_multiplier = _resolve_fx_multiplier(
        symbol=symbol,
        statement_currency=raw_currency,
        usd_to_inr_rate=usd_to_inr_rate,
    )
    if fx_multiplier != 1.0:
        logger.info(
            "Converting {sym} statement values from {curr} to INR at {fx}x",
            sym=symbol,
            curr=statement_currency,
            fx=fx_multiplier,
        )

    inc_annual = tkr.income_stmt
    bal_annual = tkr.balance_sheet
    cf_annual = tkr.cashflow

    inc_qtr = tkr.quarterly_income_stmt
    bal_qtr = tkr.quarterly_balance_sheet
    cf_qtr = tkr.quarterly_cashflow

    def _merge_period_frames(
        inc: pd.DataFrame, bal: pd.DataFrame, cf: pd.DataFrame, period_type: str
    ) -> list[dict[str, Any]]:
        merged_by_date: dict[str, dict[str, Any]] = {}
        for frame in (inc, bal, cf):
            for row in _normalize_statement_df(
                frame,
                symbol=symbol,
                period_type=period_type,
                fx_multiplier=fx_multiplier,
            ):
                key = row["period_end"]
                existing = merged_by_date.setdefault(key, row)
                for k, v in row.items():
                    if v is not None:
                        existing[k] = v
        return sorted(merged_by_date.values(), key=lambda r: r["period_end"], reverse=True)

    annual_rows = _merge_period_frames(inc_annual, bal_annual, cf_annual, "annual")
    quarterly_rows = _merge_period_frames(inc_qtr, bal_qtr, cf_qtr, "quarterly")

    market_cap_raw = info.get("marketCap")
    snapshot = {
        "symbol": symbol,
        "as_of_date": target_date.isoformat(),
        "current_price": info.get("currentPrice") or info.get("regularMarketPrice"),
        "market_cap_cr": round(float(market_cap_raw) / CRORE_DIVISOR, 2) if market_cap_raw else None,
        "trailing_pe": round(float(info["trailingPE"]), 2) if info.get("trailingPE") else None,
        "dividend_yield_pct": _normalize_dividend_yield_pct(info.get("dividendYield")),
        "source": "yfinance",
    }

    payload = {
        "symbol": symbol,
        "yf_ticker": yf_ticker,
        "statement_currency": statement_currency,
        "fx_rate_to_inr": fx_multiplier,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "annual_statements": annual_rows,
        "quarterly_statements": quarterly_rows,
        "market_snapshot": snapshot,
    }
    cache_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    logger.info(
        "Cached {sym} ({curr}, fx={fx}): {a} annual, {q} quarterly periods -> {path}",
        sym=symbol,
        curr=statement_currency,
        fx=fx_multiplier,
        a=len(annual_rows),
        q=len(quarterly_rows),
        path=cache_path,
    )
    return payload