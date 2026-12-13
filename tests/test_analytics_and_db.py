from __future__ import annotations

import os
from pathlib import Path
import sys
from urllib.parse import unquote, urlparse

import numpy as np
import pandas as pd
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

CRORE_DIVISOR = 1e7
USD_FX_RATE = 85.0


def scale_to_crores(raw_val: float, symbol: str) -> float:
    fx = USD_FX_RATE if symbol == "INFY" else 1.0
    return (raw_val * fx) / CRORE_DIVISOR


def safe_ratio(numerator: float, denominator: float) -> float:
    if pd.isna(numerator) or pd.isna(denominator) or denominator == 0:
        return np.nan
    return float(numerator) / float(denominator)


def parse_conn_from_url(db_url: str) -> dict[str, str]:
    normalized = db_url.replace("postgresql+psycopg2://", "postgresql://", 1)
    parsed = urlparse(normalized)
    return {
        "dbname": unquote((parsed.path or "").lstrip("/")),
        "host": parsed.hostname or "",
        "port": str(parsed.port or ""),
        "user": unquote(parsed.username or ""),
        "password": unquote(parsed.password or ""),
    }


def test_infy_usd_to_inr_crore_scaling() -> None:
    # Example raw USD value -> converted to INR Crores at 85.0x / 1e7
    raw_usd = 1_000_000_000.0  # $1B
    expected_cr = (raw_usd * 85.0) / 1e7  # 8500.0 Cr
    assert scale_to_crores(raw_usd, "INFY") == pytest.approx(expected_cr)


def test_non_usd_peer_stays_at_1x_crore_scaling() -> None:
    raw_inr = 1_301_440_000_000.0  # 130,144 Cr in raw INR
    assert scale_to_crores(raw_inr, "HCLTECH") == pytest.approx(130144.0)


@pytest.mark.parametrize(
    ("num", "den", "expected"),
    [
        (150.0, 100.0, 1.5),
        (150.0, 0.0, np.nan),
        (150.0, np.nan, np.nan),
        (np.nan, 100.0, np.nan),
    ],
)
def test_safe_ratio_guards_zero_and_nan(num: float, den: float, expected: float) -> None:
    result = safe_ratio(num, den)
    if np.isnan(expected):
        assert np.isnan(result)
    else:
        assert result == pytest.approx(expected)


def test_parse_conn_from_url_decodes_password() -> None:
    url = "postgresql+psycopg2://postgres:soham%4027@localhost:5432/it_earnings"
    parsed = parse_conn_from_url(url)
    assert parsed == {
        "dbname": "it_earnings",
        "host": "localhost",
        "port": "5432",
        "user": "postgres",
        "password": "soham@27",
    }