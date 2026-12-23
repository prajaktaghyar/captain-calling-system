"""Safe PostgreSQL backup helper that reads DATABASE_URL from .env (no hardcoded passwords).

Run via:
    python -m backend.backup
or double-click backup_db.bat.
"""

from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import unquote, urlparse

from backend.config import get_settings


def _find_pg_dump() -> str:
    on_path = shutil.which("pg_dump")
    if on_path:
        return on_path
    candidates = [
        r"C:\Program Files\PostgreSQL\19\bin\pg_dump.exe",
        r"C:\Program Files\PostgreSQL\18\bin\pg_dump.exe",
        r"C:\Program Files\PostgreSQL\17\bin\pg_dump.exe",
        r"C:\Program Files\PostgreSQL\16\bin\pg_dump.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    raise FileNotFoundError("Could not find pg_dump.exe. Check your PostgreSQL installation.")


def run_backup() -> Path:
    db_url = get_settings().database_url
    if not db_url.startswith("postgresql"):
        raise RuntimeError("Backup helper supports PostgreSQL DATABASE_URL values only.")

    parsed = urlparse(db_url)
    host = parsed.hostname or "localhost"
    port = str(parsed.port or 5432)
    username = unquote(parsed.username or "postgres")
    password = unquote(parsed.password or "")
    db_name = (parsed.path or "").lstrip("/")

    backups_dir = Path(__file__).resolve().parent.parent / "backups"
    backups_dir.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    output_file = backups_dir / f"{db_name}_{timestamp}.sql"

    pg_dump = _find_pg_dump()
    env = os.environ.copy()
    env["PGPASSWORD"] = password

    subprocess.run(
        [
            pg_dump,
            "-h",
            host,
            "-p",
            port,
            "-U",
            username,
            "-d",
            db_name,
            "-f",
            str(output_file),
        ],
        env=env,
        check=True,
    )
    print(f"Backup saved successfully: {output_file}")
    return output_file


if __name__ == "__main__":
    try:
        run_backup()
    except Exception as exc:
        print(f"ERROR: Backup failed: {exc}", file=sys.stderr)
        sys.exit(1)
