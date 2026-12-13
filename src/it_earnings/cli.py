from __future__ import annotations

from pathlib import Path
from typing import Optional

from loguru import logger
import typer

from it_earnings.analytics.peer_benchmark import build_latest_peer_snapshot, project_linear_baseline
from it_earnings.analytics.ratios import compute_earnings_metrics
from it_earnings.config import load_app_config
from it_earnings.db.repository import EarningsRepository
from it_earnings.ingest.financials import fetch_and_cache_ticker
from it_earnings.ingest.validator import validate_financial_rows, validate_market_snapshot
from it_earnings.reporting.digest import write_sector_digest

app = typer.Typer(help="NSE IT Sector Earnings Analysis Pipeline CLI")


@app.command()
def ingest(
    config_path: Optional[Path] = typer.Option(None, help="Path to companies.yaml"),
    project_root: Optional[Path] = typer.Option(None, help="Project root directory"),
) -> None:
    """Fetch financial statements and market snapshots, validate, and upsert into PostgreSQL."""
    cfg = load_app_config(project_root=project_root, companies_yaml_path=config_path)
    repo = EarningsRepository(cfg.database_url)

    repo.upsert_companies(
        [
            {
                "symbol": c.symbol,
                "yf_ticker": c.yf_ticker,
                "company_name": c.company_name,
                "tier": c.tier,
                "sector": c.sector,
            }
            for c in cfg.companies
        ]
    )

    total_valid_stmt = 0
    total_rejected_stmt = 0

    for comp in cfg.companies:
        payload = fetch_and_cache_ticker(
            symbol=comp.symbol,
            yf_ticker=comp.yf_ticker,
            raw_dir=cfg.raw_data_dir,
        )
        combined_rows = payload.get("annual_statements", []) + payload.get("quarterly_statements", [])
        valid_rows, rejected_rows = validate_financial_rows(combined_rows)
        repo.upsert_financial_statements(valid_rows)

        total_valid_stmt += len(valid_rows)
        total_rejected_stmt += len(rejected_rows)

        valid_snap = validate_market_snapshot(payload.get("market_snapshot") or {})
        if valid_snap:
            repo.upsert_market_snapshot(valid_snap)

    logger.info(
        "Ingestion complete: {ok} valid statement rows upserted, {bad} rejected",
        ok=total_valid_stmt,
        bad=total_rejected_stmt,
    )


@app.command()
def analyze(
    period_type: str = typer.Option("annual", help="Statement frequency: annual or quarterly"),
    config_path: Optional[Path] = typer.Option(None, help="Path to companies.yaml"),
    project_root: Optional[Path] = typer.Option(None, help="Project root directory"),
) -> None:
    """Compute metrics, peer benchmarks, baseline projections, and write digest files."""
    cfg = load_app_config(project_root=project_root, companies_yaml_path=config_path)
    repo = EarningsRepository(cfg.database_url)

    raw_df = repo.fetch_statements_df(period_type=period_type)
    metrics_df = compute_earnings_metrics(raw_df)
    peer_df = build_latest_peer_snapshot(metrics_df)
    proj_df = project_linear_baseline(metrics_df, metric_col="revenue_cr", periods_ahead=2)

    if not proj_df.empty:
        proj_path = cfg.processed_data_dir / f"revenue_baseline_{period_type}.csv"
        cfg.processed_data_dir.mkdir(parents=True, exist_ok=True)
        proj_df.to_csv(proj_path, index=False)

    csv_path, md_path = write_sector_digest(peer_df, cfg.processed_data_dir, period_type=period_type)
    logger.info("Digest written to {csv} and {md}", csv=csv_path, md=md_path)


@app.command("run-all")
def run_all(
    period_type: str = typer.Option("annual", help="Statement frequency: annual or quarterly"),
    config_path: Optional[Path] = typer.Option(None, help="Path to companies.yaml"),
    project_root: Optional[Path] = typer.Option(None, help="Project root directory"),
) -> None:
    """Run full ingestion followed by analytics and digest export."""
    ingest(config_path=config_path, project_root=project_root)
    analyze(period_type=period_type, config_path=config_path, project_root=project_root)


if __name__ == "__main__":
    app()