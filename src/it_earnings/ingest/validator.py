from __future__ import annotations

from datetime import date, timedelta
import math
from typing import Any, Literal

from loguru import logger
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


def _clean_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(num) or math.isinf(num):
        return None
    return round(num, 2)


class FinancialStatementRecord(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    symbol: str = Field(..., min_length=1, max_length=20)
    period_end: date
    period_type: Literal["annual", "quarterly"]
    source: str = Field(default="yfinance", min_length=1, max_length=40)

    revenue_cr: float | None = None
    operating_income_cr: float | None = None
    net_income_cr: float | None = None
    operating_cash_flow_cr: float | None = None
    capex_cr: float | None = None
    total_assets_cr: float | None = None
    total_equity_cr: float | None = None
    total_debt_cr: float | None = None
    receivables_cr: float | None = None

    @field_validator(
        "revenue_cr",
        "operating_income_cr",
        "net_income_cr",
        "operating_cash_flow_cr",
        "capex_cr",
        "total_assets_cr",
        "total_equity_cr",
        "total_debt_cr",
        "receivables_cr",
        mode="before",
    )
    @classmethod
    def sanitize_numeric(cls, v: Any) -> float | None:
        return _clean_float(v)

    @field_validator("period_end")
    @classmethod
    def validate_period_end(cls, v: date) -> date:
        min_allowed = date(1995, 1, 1)
        max_allowed = date.today() + timedelta(days=7)
        if v < min_allowed or v > max_allowed:
            raise ValueError(f"period_end {v} is outside allowed bounds [{min_allowed}, {max_allowed}]")
        return v

    @model_validator(mode="after")
    def validate_domain_sanity(self) -> "FinancialStatementRecord":
        if self.revenue_cr is None and self.net_income_cr is None:
            raise ValueError(f"Statement for {self.symbol} ({self.period_end}) lacks both revenue and net income")

        if self.total_assets_cr is not None and self.total_assets_cr < 0:
            raise ValueError(f"Negative total_assets_cr ({self.total_assets_cr}) for {self.symbol}")

        if self.total_debt_cr is not None and self.total_debt_cr < 0:
            raise ValueError(f"Negative total_debt_cr ({self.total_debt_cr}) for {self.symbol}")

        if self.receivables_cr is not None and self.receivables_cr < 0:
            raise ValueError(f"Negative receivables_cr ({self.receivables_cr}) for {self.symbol}")

        if self.capex_cr is not None and self.capex_cr < 0:
            logger.warning(
                "Negative capex_cr ({capex}) for {sym} on {dt}; taking absolute magnitude for CapEx",
                capex=self.capex_cr,
                sym=self.symbol,
                dt=self.period_end,
            )
            self.capex_cr = abs(self.capex_cr)

        return self


class MarketSnapshotRecord(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    symbol: str = Field(..., min_length=1, max_length=20)
    as_of_date: date
    current_price: float | None = None
    market_cap_cr: float | None = None
    trailing_pe: float | None = None
    dividend_yield_pct: float | None = None
    source: str = Field(default="yfinance", min_length=1, max_length=40)

    @field_validator(
        "current_price",
        "market_cap_cr",
        "trailing_pe",
        "dividend_yield_pct",
        mode="before",
    )
    @classmethod
    def sanitize_market_numeric(cls, v: Any) -> float | None:
        return _clean_float(v)

    @model_validator(mode="after")
    def validate_market_sanity(self) -> "MarketSnapshotRecord":
        if self.current_price is not None and self.current_price <= 0:
            raise ValueError(f"Non-positive current_price ({self.current_price}) for {self.symbol}")
        if self.market_cap_cr is not None and self.market_cap_cr <= 0:
            raise ValueError(f"Non-positive market_cap_cr ({self.market_cap_cr}) for {self.symbol}")
        return self


def validate_financial_rows(raw_rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (valid_rows, rejected_rows_with_errors) without aborting valid records."""
    valid: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for row in raw_rows:
        try:
            validated = FinancialStatementRecord.model_validate(row)
            valid.append(validated.model_dump(mode="python"))
        except Exception as exc:
            logger.warning("Rejected financial row for {sym}: {err}", sym=row.get("symbol"), err=exc)
            rejected.append({"row": row, "error": str(exc)})

    return valid, rejected


def validate_market_snapshot(raw_snapshot: dict[str, Any]) -> dict[str, Any] | None:
    """Validate a single market snapshot dictionary; return None if invalid."""
    try:
        validated = MarketSnapshotRecord.model_validate(raw_snapshot)
        return validated.model_dump(mode="python")
    except Exception as exc:
        logger.warning("Rejected market snapshot for {sym}: {err}", sym=raw_snapshot.get("symbol"), err=exc)
        return None