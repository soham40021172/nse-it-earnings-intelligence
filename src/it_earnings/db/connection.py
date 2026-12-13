from __future__ import annotations

import shutil
import subprocess


def resolve_psql_executable() -> str:
    psql_path = shutil.which("psql")
    if not psql_path:
        raise FileNotFoundError(
            "Could not find 'psql' in PATH. Add PostgreSQL's bin directory (e.g. C:\\Program Files\\PostgreSQL\\17\\bin) to PATH."
        )
    return psql_path


def run_psql_sql(
    database_url: str,
    sql: str,
    *,
    fetch_csv: bool = False,
) -> str:
    """Execute SQL against PostgreSQL via psql and return stdout."""
    if not database_url:
        raise ValueError("DATABASE_URL must be provided")

    pg_uri = database_url.replace("postgresql+psycopg2://", "postgresql://", 1).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )
    psql_exe = resolve_psql_executable()

    cmd = [psql_exe, pg_uri, "-v", "ON_ERROR_STOP=1", "-q"]
    if fetch_csv:
        cmd.extend(["--csv", "-c", sql])
    else:
        cmd.extend(["-c", sql])

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed (exit {proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout