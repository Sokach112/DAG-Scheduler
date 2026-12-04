"""Prepare the Render Postgres schema safely.

A failed first boot can leave application tables without an alembic_version
row. If those tables already contain the current schema, stamp the baseline
instead of trying to CREATE existing tables.
"""

import os
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ["DAG_SKIP_INIT_DB"] = "1"

from api.db import DATABASE_URL  # noqa: E402


REQUIRED_COLUMNS = {
    "users": {"org_id", "is_superadmin", "mfa_enabled"},
    "workspaces": {"org_id"},
    "projects": {"timezone_mode", "timezone", "version"},
}


def main() -> int:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    core_tables = set(REQUIRED_COLUMNS)

    config = Config(os.path.join(ROOT, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    config.set_main_option("sqlalchemy.url", DATABASE_URL)

    if "alembic_version" not in tables and tables & core_tables:
        for table, required in REQUIRED_COLUMNS.items():
            if table not in tables:
                print(f"Existing schema is partial: missing {table}")
                return 1
            columns = {c["name"] for c in inspector.get_columns(table)}
            missing = required - columns
            if missing:
                print(
                    f"Existing {table} schema is older than the baseline; "
                    f"missing {sorted(missing)}. Recreate the Render database "
                    "or run a custom migration.")
                return 1
        print("Existing schema has no alembic_version; stamping baseline.")
        command.stamp(config, "head")

    command.upgrade(config, "head")
    print("Database migrations are at head.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
