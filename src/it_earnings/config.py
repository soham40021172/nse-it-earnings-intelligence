from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import yaml


@dataclass(frozen=True)
class CompanyConfig:
    symbol: str
    yf_ticker: str
    company_name: str
    tier: str
    sector: str = "Information Technology"


@dataclass(frozen=True)
class AppConfig:
    database_url: str
    project_root: Path
    raw_data_dir: Path
    processed_data_dir: Path
    sector: str = "Information Technology"
    currency: str = "INR"
    reporting_unit: str = "crores"
    companies: list[CompanyConfig] = field(default_factory=list)


def load_app_config(
    project_root: Path | None = None,
    companies_yaml_path: Path | None = None,
) -> AppConfig:
    root = (project_root or Path.cwd()).resolve()
    load_dotenv(root / ".env", override=False)

    database_url = os.getenv("DATABASE_URL", "").strip()
    raw_dir = Path(os.getenv("RAW_DATA_DIR", root / "data" / "raw")).resolve()
    processed_dir = Path(os.getenv("PROCESSED_DATA_DIR", root / "data" / "processed")).resolve()

    yaml_path = (companies_yaml_path or (root / "config" / "companies.yaml")).resolve()
    if not yaml_path.exists():
        raise FileNotFoundError(f"Companies config not found at {yaml_path}")

    with yaml_path.open("r", encoding="utf-8") as handle:
        raw_cfg: dict[str, Any] = yaml.safe_load(handle) or {}

    sector = str(raw_cfg.get("sector", "Information Technology"))
    currency = str(raw_cfg.get("currency", "INR"))
    reporting_unit = str(raw_cfg.get("reporting_unit", "crores"))

    companies: list[CompanyConfig] = []
    for item in raw_cfg.get("companies", []):
        companies.append(
            CompanyConfig(
                symbol=str(item["symbol"]).strip().upper(),
                yf_ticker=str(item["yf_ticker"]).strip(),
                company_name=str(item.get("company_name") or item.get("name") or item["symbol"]).strip(),
                tier=str(item.get("tier", "large_cap")).strip(),
                sector=str(item.get("sector", sector)).strip(),
            )
        )

    return AppConfig(
        database_url=database_url,
        project_root=root,
        raw_data_dir=raw_dir,
        processed_data_dir=processed_dir,
        sector=sector,
        currency=currency,
        reporting_unit=reporting_unit,
        companies=companies,
    )