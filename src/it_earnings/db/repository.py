from __future__ import annotations

from datetime import date
from io import StringIO
from typing import Any

from loguru import logger
import pandas as pd

from it_earnings.db.connection import run_psql_sql


def _sql_literal(val: Any) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return "NULL"
    if isinstance(val, bool):
        return "TRUE" if val else "FALSE"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, date):
        return f"'{val.isoformat()}'"
    text_val = str(val).replace("'", "''")
    return f"'{text_val}'"


class EarningsRepository:
    """Idempotent persistence and analytical read helpers for PostgreSQL via psql."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def upsert_companies(self, companies: list[dict[str, Any]]) -> int:
        if not companies:
            return 0

        values_sql: list[str] = []
        for c in companies:
            symbol = c["symbol"]
            yf_ticker = c["yf_ticker"]
            company_name = c.get("company_name") or c.get("name") or symbol
            tier = c.get("tier", "large_cap")
            sector = c.get("sector", "Information Technology")
            values_sql.append(
                f"({_sql_literal(symbol)}, {_sql_literal(yf_ticker)}, {_sql_literal(company_name)}, {_sql_literal(tier)}, {_sql_literal(sector)})"
            )

        sql = f"""
            INSERT INTO companies (symbol, yf_ticker, company_name, tier, sector)
            VALUES {', '.join(values_sql)}
            ON CONFLICT (symbol) DO UPDATE SET
                yf_ticker = EXCLUDED.yf_ticker,
                company_name = EXCLUDED.company_name,
                tier = EXCLUDED.tier,
                sector = EXCLUDED.sector;
        """
        run_psql_sql(self.database_url, sql)
        logger.info("Upserted {count} company records", count=len(companies))
        return len(companies)

    def _get_symbol_to_id_map(self) -> dict[str, int]:
        csv_out = run_psql_sql(self.database_url, "SELECT symbol, company_id FROM companies;", fetch_csv=True)
        if not csv_out.strip():
            return {}
        df = pd.read_csv(StringIO(csv_out))
        return {str(r["symbol"]): int(r["company_id"]) for _, r in df.iterrows()}

    def upsert_financial_statements(self, rows: list[dict[str, Any]]) -> int:
        if not rows:
            return 0

        symbol_map = self._get_symbol_to_id_map()
        values_sql: list[str] = []

        for r in rows:
            company_id = r.get("company_id") or symbol_map.get(r["symbol"])
            if company_id is None:
                logger.warning("Skipping statement row for unknown symbol {sym}", sym=r["symbol"])
                continue

            tuple_sql = ", ".join(
                [
                    _sql_literal(int(company_id)),
                    _sql_literal(r["period_end"]),
                    _sql_literal(r["period_type"]),
                    _sql_literal(r.get("source", "yfinance")),
                    _sql_literal(r.get("revenue_cr")),
                    _sql_literal(r.get("operating_income_cr")),
                    _sql_literal(r.get("net_income_cr")),
                    _sql_literal(r.get("operating_cash_flow_cr")),
                    _sql_literal(r.get("capex_cr")),
                    _sql_literal(r.get("total_assets_cr")),
                    _sql_literal(r.get("total_equity_cr")),
                    _sql_literal(r.get("total_debt_cr")),
                    _sql_literal(r.get("receivables_cr")),
                ]
            )
            values_sql.append(f"({tuple_sql})")

        if not values_sql:
            return 0

        sql = f"""
            INSERT INTO financial_statements (
                company_id,
                period_end,
                period_type,
                source,
                revenue_cr,
                operating_income_cr,
                net_income_cr,
                operating_cash_flow_cr,
                capex_cr,
                total_assets_cr,
                total_equity_cr,
                total_debt_cr,
                receivables_cr
            )
            VALUES {', '.join(values_sql)}
            ON CONFLICT ON CONSTRAINT uq_company_period_type DO UPDATE SET
                source = EXCLUDED.source,
                revenue_cr = COALESCE(EXCLUDED.revenue_cr, financial_statements.revenue_cr),
                operating_income_cr = COALESCE(EXCLUDED.operating_income_cr, financial_statements.operating_income_cr),
                net_income_cr = COALESCE(EXCLUDED.net_income_cr, financial_statements.net_income_cr),
                operating_cash_flow_cr = COALESCE(EXCLUDED.operating_cash_flow_cr, financial_statements.operating_cash_flow_cr),
                capex_cr = COALESCE(EXCLUDED.capex_cr, financial_statements.capex_cr),
                total_assets_cr = COALESCE(EXCLUDED.total_assets_cr, financial_statements.total_assets_cr),
                total_equity_cr = COALESCE(EXCLUDED.total_equity_cr, financial_statements.total_equity_cr),
                total_debt_cr = COALESCE(EXCLUDED.total_debt_cr, financial_statements.total_debt_cr),
                receivables_cr = COALESCE(EXCLUDED.receivables_cr, financial_statements.receivables_cr),
                updated_at = NOW();
        """
        run_psql_sql(self.database_url, sql)
        logger.info("Upserted {count} financial statement rows", count=len(values_sql))
        return len(values_sql)

    def upsert_market_snapshot(self, snapshot: dict[str, Any]) -> int:
        if not snapshot:
            return 0

        symbol_map = self._get_symbol_to_id_map()
        company_id = snapshot.get("company_id") or symbol_map.get(snapshot["symbol"])
        if company_id is None:
            logger.warning("Skipping market snapshot for unknown symbol {sym}", sym=snapshot["symbol"])
            return 0

        tuple_sql = ", ".join(
            [
                _sql_literal(int(company_id)),
                _sql_literal(snapshot["as_of_date"]),
                _sql_literal(snapshot.get("current_price")),
                _sql_literal(snapshot.get("market_cap_cr")),
                _sql_literal(snapshot.get("trailing_pe")),
                _sql_literal(snapshot.get("dividend_yield_pct")),
                _sql_literal(snapshot.get("source", "yfinance")),
            ]
        )

        sql = f"""
            INSERT INTO market_snapshots (
                company_id,
                as_of_date,
                current_price,
                market_cap_cr,
                trailing_pe,
                dividend_yield_pct,
                source
            )
            VALUES ({tuple_sql})
            ON CONFLICT ON CONSTRAINT uq_company_snapshot_date DO UPDATE SET
                current_price = COALESCE(EXCLUDED.current_price, market_snapshots.current_price),
                market_cap_cr = COALESCE(EXCLUDED.market_cap_cr, market_snapshots.market_cap_cr),
                trailing_pe = COALESCE(EXCLUDED.trailing_pe, market_snapshots.trailing_pe),
                dividend_yield_pct = COALESCE(EXCLUDED.dividend_yield_pct, market_snapshots.dividend_yield_pct),
                source = EXCLUDED.source;
        """
        run_psql_sql(self.database_url, sql)
        return 1

    def fetch_statements_df(self, period_type: str = "annual") -> pd.DataFrame:
        sql = f"""
            SELECT
                c.symbol,
                c.company_name,
                c.tier,
                fs.period_end,
                fs.period_type,
                fs.source,
                fs.revenue_cr,
                fs.operating_income_cr,
                fs.net_income_cr,
                fs.operating_cash_flow_cr,
                fs.capex_cr,
                fs.total_assets_cr,
                fs.total_equity_cr,
                fs.total_debt_cr,
                fs.receivables_cr
            FROM financial_statements fs
            JOIN companies c ON c.company_id = fs.company_id
            WHERE fs.period_type = {_sql_literal(period_type)}
            ORDER BY c.symbol, fs.period_end ASC;
        """
        csv_out = run_psql_sql(self.database_url, sql, fetch_csv=True)
        if not csv_out.strip():
            return pd.DataFrame()
        return pd.read_csv(StringIO(csv_out))