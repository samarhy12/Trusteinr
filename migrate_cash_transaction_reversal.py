"""
Migration: add cash transaction reversal columns.

Standalone — does NOT import the Flask app or ORM models, so it works even
when the database is missing the new columns (which would crash app startup,
e.g. on the login page).

Reads DATABASE_URL from the environment or .env file.
Supports MySQL (pymysql), PostgreSQL, and SQLite.

Safe ordering for deploys: upload THIS file first, run it, then upload the
rest of the updated code.
"""

import os
import sys
import io
from pathlib import Path

if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except ImportError:
    pass

from sqlalchemy import create_engine, inspect, text

BASE_DIR = Path(__file__).resolve().parent


def get_database_url():
    url = os.environ.get("DATABASE_URL")
    if not url:
        return "sqlite:///{}".format(BASE_DIR / "instance" / "trusteinr.db")

    if url.startswith("sqlite"):
        if url.startswith("sqlite:///"):
            rel = url.split("://", 1)[1].lstrip("/")
            if not rel:
                return "sqlite:///{}".format(BASE_DIR / "instance" / "trusteinr.db")
            p = Path(rel)
            if not p.is_absolute():
                p = BASE_DIR / p
            return "sqlite:///{}".format(p)
    return url


def column_exists(insp, table, column):
    return column in [c["name"] for c in insp.get_columns(table)]


def dt_type(dialect):
    return "TIMESTAMP" if dialect == "postgresql" else "DATETIME"


def int_type(dialect):
    return "INTEGER" if dialect == "sqlite" else "INT"


def main():
    url = get_database_url()
    engine = create_engine(url)
    dialect = engine.dialect.name
    print("=" * 60)
    print("Cash Transaction Reversal Migration")
    print("Database:", url.split("@")[0].split("://")[0] + "://***", "| dialect:", dialect)
    print("=" * 60)

    if dialect not in ("mysql", "sqlite", "postgresql"):
        print("Unsupported dialect:", dialect)
        sys.exit(1)

    if not inspect(engine).has_table("cash_transactions"):
        print("[ERROR] cash_transactions table not found — is the database correct?")
        sys.exit(1)

    with engine.begin() as conn:
        insp = inspect(conn)

        for col, ddl in [
            ("reversed_by_id", int_type(dialect)),
            ("reversed_at", dt_type(dialect)),
            ("reversal_reason", "VARCHAR(255)"),
            ("original_tx_id", int_type(dialect)),
        ]:
            if not column_exists(insp, "cash_transactions", col):
                print("Adding cash_transactions.{} ...".format(col))
                conn.execute(text(
                    "ALTER TABLE cash_transactions ADD COLUMN {} {}".format(col, ddl)))
                print("[OK] added")
            else:
                print("[OK] cash_transactions.{} already exists".format(col))

    # --- verify ---
    insp = inspect(engine)
    cols = [c["name"] for c in insp.get_columns("cash_transactions")]
    for col in ("reversed_by_id", "reversed_at", "reversal_reason", "original_tx_id"):
        assert col in cols, "{} missing".format(col)

    print("=" * 60)
    print("Migration completed and verified successfully!")
    print("=" * 60)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("\n[ERROR] Migration failed: {}".format(e))
        import traceback
        traceback.print_exc()
        sys.exit(1)
