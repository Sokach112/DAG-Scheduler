"""Prepare the Render Postgres schema safely.

A failed first boot can leave application tables without an alembic_version
row. If those tables already contain the current schema, stamp the baseline
instead of trying to CREATE existing tables.
"""

import os
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ["DAG_SKIP_INIT_DB"] = "1"

from api.db import DATABASE_URL  # noqa: E402


REQUIRED_COLUMNS = {
    "users": {"org_id", "is_superadmin", "mfa_enabled"},
    "workspaces": {"org_id"},
    "projects": {"timezone_mode", "timezone", "version"},
}

CURRENT_TABLES = {"organizations", "organization_members", "project_members"}
OLD_BASELINE = "00d210b7f8f7"
MEMBERSHIP_REVISION = "b7e4a1c2d3f4"


def main() -> int:
    engine = create_engine(DATABASE_URL, pool_pre_ping=True)
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    core_tables = set(REQUIRED_COLUMNS)
    version_rows = 0
    if "alembic_version" in tables:
        with engine.connect() as connection:
            version_rows = int(connection.execute(
                text("SELECT COUNT(*) FROM alembic_version")).scalar() or 0)

    config = Config(os.path.join(ROOT, "alembic.ini"))
    config.set_main_option("script_location", os.path.join(ROOT, "migrations"))
    config.set_main_option("sqlalchemy.url", DATABASE_URL)

    if version_rows == 0 and tables & core_tables:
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

        user_session_columns = {
            c["name"] for c in inspector.get_columns("user_sessions")}
        project_columns = {
            c["name"] for c in inspector.get_columns("projects")}
        has_membership_schema = (
            CURRENT_TABLES <= tables and "active_org_id" in user_session_columns)
        has_category_schema = "categories_json" in project_columns
        if has_membership_schema and has_category_schema:
            print("Existing current schema has no alembic_version; stamping head.")
            command.stamp(config, "head")
        elif has_membership_schema:
            print(
                "Existing membership schema lacks categories; stamping the "
                "membership revision and applying the category delta.")
            command.stamp(config, MEMBERSHIP_REVISION)
        else:
            # The failed older deployment created the pre-membership schema.
            print(
                "Existing older schema has no alembic_version; stamping "
                "the pre-membership baseline and applying the deltas.")
            command.stamp(config, OLD_BASELINE)

    command.upgrade(config, "head")
    print("Database migrations are at head.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
