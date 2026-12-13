# digest.py
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


def _fmt_num(val: object, decimals: int = 2, suffix: str = "", signed: bool = False) -> str:
    if val is None or pd.isna(val):
        return "-"
    num = float(val)
    fmt = f"{{:+,.{decimals}f}}" if signed else f"{{:,.{decimals}f}}"
    return f"{fmt.format(num)}{suffix}"


def write_sector_digest(
    peer_snapshot_df: pd.DataFrame,
    output_dir: Path,
    period_type: str = "annual",
) -> tuple[Path, Path]:
    """Write processed CSV and a concise Markdown summary brief."""
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    csv_path = output_dir / f"it_peer_snapshot_{period_type}_{stamp}.csv"
    md_path = output_dir / f"it_earnings_brief_{period_type}_{stamp}.md"

    peer_snapshot_df.to_csv(csv_path, index=False)

    med_opm = _fmt_num(peer_snapshot_df.get("operating_margin_pct_sector_median", pd.Series(dtype=float)).iloc[0] if "operating_margin_pct_sector_median" in peer_snapshot_df.columns and not peer_snapshot_df.empty else None, 2, "%")
    med_cfo_pat = _fmt_num(peer_snapshot_df.get("cfo_to_pat_ratio_sector_median", pd.Series(dtype=float)).iloc[0] if "cfo_to_pat_ratio_sector_median" in peer_snapshot_df.columns and not peer_snapshot_df.empty else None, 2, "x")
    med_de = _fmt_num(peer_snapshot_df.get("debt_to_equity_sector_median", pd.Series(dtype=float)).iloc[0] if "debt_to_equity_sector_median" in peer_snapshot_df.columns and not peer_snapshot_df.empty else None, 2)

    lines: list[str] = [
        f"# Indian IT Sector Earnings Digest ({period_type.title()})",
        "",
        f"- **Generated (UTC):** {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}",
        f"- **Companies Covered:** {len(peer_snapshot_df)}",
        f"- **Peer Medians:** OPM `{med_opm}` | CFO/PAT `{med_cfo_pat}` | D/E `{med_de}`",
        "",
        "## Latest Peer Snapshot (INR Crores / %)",
        "",
        "| Company | Period End | Revenue (Cr) | Net Income (Cr) | OPM (%) | Rev YoY (%) | CFO/PAT | D/E |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]

    for _, r in peer_snapshot_df.iterrows():
        period_str = (
            pd.to_datetime(r["period_end"]).strftime("%Y-%m-%d")
            if pd.notna(r.get("period_end"))
            else "-"
        )
        rev = _fmt_num(r.get("revenue_cr"), 2)
        pat = _fmt_num(r.get("net_income_cr"), 2)
        opm = _fmt_num(r.get("operating_margin_pct"), 2)
        rev_yoy = _fmt_num(r.get("revenue_yoy_pct"), 2, signed=True)
        cfo_pat = _fmt_num(r.get("cfo_to_pat_ratio"), 2, "x")
        de = _fmt_num(r.get("debt_to_equity"), 2)
        lines.append(
            f"| {r['symbol']} | {period_str} | {rev} | {pat} | {opm} | {rev_yoy} | {cfo_pat} | {de} |"
        )

    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return csv_path, md_path