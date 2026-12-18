"""
Migration: add loan reversal functionality.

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


def table_exists(insp, table):
    return table in insp.get_table_names()


def bool_default(dialect):
    return "FALSE" if dialect == "postgresql" else "0"


def dt_type(dialect):
    return "TIMESTAMP" if dialect == "postgresql" else "DATETIME"


def pk_type(dialect):
    if dialect == "sqlite":
        return "INTEGER PRIMARY KEY AUTOINCREMENT"
    if dialect == "postgresql":
        return "SERIAL PRIMARY KEY"
    return "INT AUTO_INCREMENT PRIMARY KEY"


def int_type(dialect):
    return "INTEGER" if dialect == "sqlite" else "INT"


def main():
    url = get_database_url()
    engine = create_engine(url)
    dialect = engine.dialect.name
    print("=" * 60)
    print("Loan Reversal Feature Migration")
    print("Database:", url.split("@")[0].split("://")[0] + "://***", "| dialect:", dialect)
    print("=" * 60)

    if dialect not in ("mysql", "sqlite", "postgresql"):
        print("Unsupported dialect:", dialect)
        sys.exit(1)

    with engine.begin() as conn:
        insp = inspect(conn)

        # --- staff.reverse_loans_permission ---
        if table_exists(insp, "staff") and not column_exists(insp, "staff", "reverse_loans_permission"):
            print("Adding staff.reverse_loans_permission ...")
            conn.execute(text(
                "ALTER TABLE staff ADD COLUMN reverse_loans_permission BOOLEAN NOT NULL DEFAULT {}".format(
                    bool_default(dialect))))
            print("[OK] added")
        else:
            print("[OK] staff.reverse_loans_permission already exists")

        # --- loans reversal tracking columns ---
        for col, ddl in [
            ("reversed_at", dt_type(dialect)),
            ("reversed_by_id", int_type(dialect)),
            ("reversal_reason", "TEXT"),
        ]:
            if table_exists(insp, "loans") and not column_exists(insp, "loans", col):
                print("Adding loans.{} ...".format(col))
                conn.execute(text("ALTER TABLE loans ADD COLUMN {} {}".format(col, ddl)))
                print("[OK] added")
            else:
                print("[OK] loans.{} already exists".format(col))

        # --- loan_reversal_logs table ---
        if not table_exists(insp, "loan_reversal_logs"):
            print("Creating loan_reversal_logs table ...")
            conn.execute(text("""
                CREATE TABLE loan_reversal_logs (
                    id {pk},
                    loan_id {int_t} NOT NULL,
                    loan_code VARCHAR(20) NOT NULL,
                    customer_id {int_t} NOT NULL,
                    customer_name VARCHAR(120) NOT NULL,
                    principal_amount FLOAT NOT NULL,
                    reversed_by_id {int_t} NOT NULL,
                    reversed_by_name VARCHAR(120) NOT NULL,
                    reversed_at {dt} NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    reason TEXT NOT NULL,
                    ip_address VARCHAR(45),
                    FOREIGN KEY(loan_id) REFERENCES loans(id),
                    FOREIGN KEY(customer_id) REFERENCES customers(id),
                    FOREIGN KEY(reversed_by_id) REFERENCES staff(id)
                )
            """.format(pk=pk_type(dialect), int_t=int_type(dialect),
                       dt=dt_type(dialect))))
            print("[OK] created")
        else:
            print("[OK] loan_reversal_logs already exists")

        # --- grant reversal permission to existing admins ---
        print("Granting reversal permission to existing admins ...")
        result = conn.execute(text(
            "UPDATE staff SET reverse_loans_permission = {} WHERE role = 'admin'".format(
                "TRUE" if dialect == "postgresql" else "1")))
        print("[OK] updated {} admin(s)".format(result.rowcount))

    # --- verify ---
    insp = inspect(engine)
    tables = insp.get_table_names()
    if "staff" not in tables or "loans" not in tables:
        print("[ERROR] staff/loans tables not found — is the database correct?")
        sys.exit(1)
    staff_cols = [c["name"] for c in insp.get_columns("staff")]
    loans_cols = [c["name"] for c in insp.get_columns("loans")]
    assert "reverse_loans_permission" in staff_cols
    assert "reversed_at" in loans_cols and "reversed_by_id" in loans_cols and "reversal_reason" in loans_cols
    assert table_exists(insp, "loan_reversal_logs")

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
