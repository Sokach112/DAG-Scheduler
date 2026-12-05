#!/usr/bin/env python3
"""Create or repair an administrator against a remote database.

Usage:
  DATABASE_URL="postgres://..." python scripts/create_admin.py \
      --username admin --email admin@example.com --display-name Administrator

The password is prompted unless --password or ADMIN_PASSWORD is supplied.
This script never needs a Render shell; run it locally against the External
Database URL.
"""

import argparse
import getpass
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

os.environ["DAG_SKIP_INIT_DB"] = "1"


def main() -> int:
    parser = argparse.ArgumentParser(description="Create a DAG Scheduler admin")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--email", default="")
    parser.add_argument("--display-name", default="Administrator")
    parser.add_argument("--password", default=os.environ.get("ADMIN_PASSWORD"))
    parser.add_argument(
        "--database-url",
        default=(
            os.environ.get("DAG_DATABASE_URL")
            or os.environ.get("DATABASE_URL")
            or ""
        ),
    )
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="reset the password if the username already exists",
    )
    args = parser.parse_args()

    if not args.database_url:
        print("ERROR: set DAG_DATABASE_URL or DATABASE_URL, or pass --database-url.")
        return 2

    os.environ["DAG_DATABASE_URL"] = args.database_url
    os.environ.pop("DATABASE_URL", None)
    os.environ.pop("DAG_SCHEDULER_DB", None)

    from sqlalchemy import inspect

    from api import auth, db, store

    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    required = {"users", "organizations", "workspaces", "workspace_members"}
    missing = required - tables
    if missing:
        print("ERROR: database schema is not initialized. Missing tables:", sorted(missing))
        print("Run migrations first against the same External Database URL:")
        print("  DATABASE_URL='...external...' python scripts/migrate_render.py")
        return 1

    password = args.password
    if not password:
        password = getpass.getpass("Admin password (8+ characters): ")
    try:
        auth.validate_password(password)
    except Exception as exc:
        print(f"ERROR: {exc}")
        return 2

    username = auth.normalize_username(args.username)
    email = (args.email or "").strip().lower() or None
    org = store.get_or_create_default_org()
    existing = store.get_user_by_username(username)

    if existing and not args.reset_password:
        print(f"User {username!r} already exists. Use --reset-password to replace its password.")
        print("Ensure it is an administrator; workspace memberships are repaired below.")
        user = existing
        db_update = store.update_user(
            user["id"], is_admin=True, is_active=True)
        user = db_update or user
    elif existing:
        store.set_user_password(
            existing["id"], auth.hash_password(password))
        user = store.update_user(
            existing["id"], is_admin=True, is_active=True) or existing
        print(f"Reset password for {username!r}.")
    else:
        user = store.create_user(
            username=username,
            display_name=args.display_name.strip() or username,
            email=email,
            password_hash=auth.hash_password(password),
            is_admin=True,
            org_id=org["org_id"],
            is_superadmin=True,
        )
        print(f"Created administrator {username!r}.")

    # Repair superadmin flag and owner access within the default organization.
    from api.db import SessionLocal, UserModel
    with SessionLocal() as session:
        row = session.get(UserModel, user["id"])
        if row is not None:
            row.is_superadmin = True
            row.is_admin = True
            row.is_active = True
            if email:
                row.email = email
            session.commit()

    for workspace in store.list_workspaces(org_id=org["org_id"]):
        store.add_workspace_member(workspace.wsid, user["id"], "owner")
    default_workspace = store.get_or_create_default_workspace(org["org_id"])
    store.add_workspace_member(default_workspace.wsid, user["id"], "owner")

    print("")
    print("Admin ready:")
    print(f"  Username: {username}")
    if email:
        print(f"  Email:    {email}")
    print(f"  Password: {password}")
    print("")
    print("Change this password after signing in.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
