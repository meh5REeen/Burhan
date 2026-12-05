"""Apply SQL migrations in backend/database/migrations/ in order, once each.

  docker compose up -d postgres
  python scripts/migrate.py            # apply pending migrations
  python scripts/migrate.py --status   # list applied / pending
Connection comes from POSTGRES_* environment variables (defaults match docker-compose.yml).
"""
import argparse
import os
import sys
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "backend" / "database" / "migrations"


def connect():
    return psycopg2.connect(
        host=os.getenv("POSTGRES_HOST", "localhost"), port=int(os.getenv("POSTGRES_PORT", "5433")),
        user=os.getenv("POSTGRES_USER", "burhan"), password=os.getenv("POSTGRES_PASSWORD", "burhan_dev"),
        dbname=os.getenv("POSTGRES_DB", "burhan"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    files = sorted(MIGRATIONS.glob("*.sql"))
    with connect() as conn:
        conn.autocommit = False
        cur = conn.cursor()
        cur.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())")
        cur.execute("SELECT name FROM schema_migrations")
        done = {r[0] for r in cur.fetchall()}
        for f in files:
            state = "applied" if f.name in done else "pending"
            if a.status:
                print(f"{state:8} {f.name}")
            elif state == "pending":
                cur.execute(f.read_text(encoding="utf-8"))          # one transaction per file
                cur.execute("INSERT INTO schema_migrations (name) VALUES (%s)", (f.name,))
                conn.commit()
                print("applied ", f.name)
        if not a.status and all(f.name in done for f in files):
            print("nothing to apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
