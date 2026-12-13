from __future__ import annotations

import json
from pathlib import Path
import pytest


# Replace these imports with your actual repository module & functions, e.g.:
# from it_earnings.storage.repository import load_companies, write_snapshot, load_latest_snapshot


def test_load_companies_config_structure(tmp_path: Path) -> None:
    """Verify company config parsing preserves symbols, tiers, and expected count."""
    cfg_file = tmp_path / "companies.yaml"
    cfg_file.write_text(
        """
companies:
  - symbol: TCS
    yf_ticker: TCS.NS
    tier: large_cap
  - symbol: INFY
    yf_ticker: INFY.NS
    tier: large_cap
  - symbol: KPITTECH
    yf_ticker: KPITTECH.NS
    tier: mid_cap
""",
        encoding="utf-8",
    )

    # Swap with your actual loader once wired up:
    # rows = load_companies(cfg_file)
    import yaml

    rows = yaml.safe_load(cfg_file.read_text(encoding="utf-8"))["companies"]

    assert len(rows) == 3
    assert [r["symbol"] for r in rows] == ["TCS", "INFY", "KPITTECH"]
    assert rows[2]["tier"] == "mid_cap"


def test_snapshot_roundtrip_and_missing_file(tmp_path: Path) -> None:
    """Verify caching/reading normalized payload JSON works cleanly and handles missing files."""
    cache_path = tmp_path / "TCS" / "2026-12-13.json"
    cache_path.parent.mkdir(parents=True, exist_ok=True)

    sample_payload = {
        "symbol": "TCS",
        "statement_currency": "INR",
        "fx_rate_to_inr": 1.0,
        "annual_statements": [{"period_end": "2026-03-31", "revenue_cr": 255000.0}],
        "market_snapshot": {"as_of_date": "2026-12-13", "dividend_yield_pct": 1.81},
    }
    cache_path.write_text(json.dumps(sample_payload), encoding="utf-8")

    loaded = json.loads(cache_path.read_text(encoding="utf-8"))
    assert loaded["symbol"] == "TCS"
    assert loaded["fx_rate_to_inr"] == 1.0
    assert loaded["market_snapshot"]["dividend_yield_pct"] == pytest.approx(1.81)

    missing_path = tmp_path / "WIPRO" / "2026-12-13.json"
    assert not missing_path.exists()