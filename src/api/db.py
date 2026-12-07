"""SQLite persistence models for workspaces and projects.

The v0.2 hierarchy is flat: Workspace -> Project. Workspaces only carry
metadata; projects own the scheduling payload.

``origin`` and ``ddl`` are stored as ISO-8601 strings on purpose: they are
timezone-aware timestamps, and SQLite's DateTime type would silently drop
the UTC offset. Event inputs are stored as JSON (see ``store.py``).
"""

import os
import uuid
from datetime import datetime, timezone
from typing import Any, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    UniqueConstraint,
    ForeignKey,
    Integer,
    String,
    Text,
    create_engine,
    event,
    inspect,
    text,
)
from sqlalchemy.engine import Connection
from sqlalchemy.orm import (
    DeclarativeBase,
    Mapped,
    mapped_column,
    relationship,
    sessionmaker,
)

from dag_scheduler.project import DEFAULT_ORIGIN


BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _normalize_database_url() -> tuple[str, str, bool]:
    """Resolve Render/SQLAlchemy URLs and legacy SQLite path settings.

    Supported precedence:
    DAG_DATABASE_URL -> DATABASE_URL -> DAG_SCHEDULER_DB (path or URL).
    """
    raw = (
        os.environ.get("DAG_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or os.environ.get("DAG_SCHEDULER_DB")
        or os.path.join(BASE_DIR, "scheduler.db")
    ).strip()

    if raw.startswith("postgres://"):
        raw = raw.replace("postgres://", "postgresql://", 1)
    # psycopg2-binary is the guaranteed Render driver. SQLAlchemy 2.1 may
    # otherwise choose psycopg v3 for a bare postgresql:// URL.
    if raw.startswith("postgresql://"):
        raw = "postgresql+psycopg2://" + raw[len("postgresql://"):]

    if "://" not in raw:
        # Legacy DAG_SCHEDULER_DB value is a filesystem path.
        path = os.path.abspath(os.path.expanduser(raw))
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        return f"sqlite:///{path}", path, True

    is_sqlite = raw.startswith("sqlite")
    db_path = raw
    if is_sqlite:
        # Ensure the parent directory exists for sqlite:///relative paths.
        prefix = "sqlite:///"
        if raw.startswith(prefix):
            file_path = raw[len(prefix):]
            if file_path and file_path != ":memory:":
                parent = os.path.dirname(os.path.abspath(file_path))
                if parent:
                    os.makedirs(parent, exist_ok=True)
                db_path = os.path.abspath(file_path)
    return raw, db_path, is_sqlite


DATABASE_URL, DB_PATH, IS_SQLITE = _normalize_database_url()

if IS_SQLITE:
    engine = create_engine(
        DATABASE_URL,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )
else:
    engine = create_engine(
        DATABASE_URL,
        pool_pre_ping=True,
        pool_recycle=300,
    )
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def _enable_sqlite_foreign_keys(
        dbapi_connection: Any, connection_record: Any) -> None:
    """SQLite does not enforce foreign keys unless explicitly enabled."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


if IS_SQLITE:
    event.listen(engine, "connect", _enable_sqlite_foreign_keys)


class Base(DeclarativeBase):
    pass


def check_database() -> None:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))


def _utcnow() -> datetime:
    """Naive UTC timestamp for the SQLite DateTime bookkeeping columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class WorkspaceModel(Base):
    __tablename__ = "workspaces"

    wsid: Mapped[str] = mapped_column(
        String, primary_key=True, index=True,
        default=lambda: uuid.uuid4().hex[:8])
    name: Mapped[str] = mapped_column(
        String, nullable=False, default="My Workspace")
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="")
    org_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("organizations.org_id", ondelete="CASCADE"),
        nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)

    projects: Mapped[List["ProjectModel"]] = relationship(
        back_populates="workspace", cascade="all, delete-orphan")


class OrganizationModel(Base):
    __tablename__ = "organizations"

    org_id: Mapped[str] = mapped_column(
        String, primary_key=True, index=True,
        default=lambda: uuid.uuid4().hex[:8])
    name: Mapped[str] = mapped_column(
        String, nullable=False, default="Default organization")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)


class OrganizationMemberModel(Base):
    __tablename__ = "organization_members"
    __table_args__ = (UniqueConstraint("org_id", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    org_id: Mapped[str] = mapped_column(
        String, ForeignKey("organizations.org_id", ondelete="CASCADE"),
        nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True)
    role: Mapped[str] = mapped_column(
        String, nullable=False, default="member", server_default="member")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(
        String, primary_key=True, index=True,
        default=lambda: uuid.uuid4().hex[:12])
    username: Mapped[str] = mapped_column(
        String, nullable=False, unique=True, index=True)
    display_name: Mapped[str] = mapped_column(
        String, nullable=False, default="")
    email: Mapped[Optional[str]] = mapped_column(
        String, nullable=True, index=True)
    org_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("organizations.org_id", ondelete="CASCADE"),
        nullable=True, index=True)
    is_superadmin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0")
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    is_admin: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0")
    mfa_secret: Mapped[Optional[str]] = mapped_column(
        String, nullable=True)
    mfa_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0")
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)


class UserSessionModel(Base):
    __tablename__ = "user_sessions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True)
    active_org_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("organizations.org_id", ondelete="SET NULL"),
        nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)


class PasswordResetModel(Base):
    __tablename__ = "password_resets"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True)


class InvitationModel(Base):
    __tablename__ = "invitations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    email: Mapped[str] = mapped_column(String, nullable=False, index=True)
    org_id: Mapped[Optional[str]] = mapped_column(
        String, ForeignKey("organizations.org_id", ondelete="CASCADE"),
        nullable=True, index=True)
    invited_by: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    workspace_ids_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]")
    role: Mapped[str] = mapped_column(
        String, nullable=False, default="editor")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    accepted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True)


class MfaChallengeModel(Base):
    __tablename__ = "mfa_challenges"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime, nullable=True)


class WorkspaceMemberModel(Base):
    __tablename__ = "workspace_members"
    __table_args__ = (UniqueConstraint("wsid", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wsid: Mapped[str] = mapped_column(
        String, ForeignKey("workspaces.wsid", ondelete="CASCADE"),
        nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True)
    role: Mapped[str] = mapped_column(
        String, nullable=False, default="editor", server_default="editor")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)


class ProjectMemberModel(Base):
    __tablename__ = "project_members"
    __table_args__ = (UniqueConstraint("prid", "user_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prid: Mapped[str] = mapped_column(
        String, ForeignKey("projects.prid", ondelete="CASCADE"),
        nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(
        String, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True)
    role: Mapped[str] = mapped_column(
        String, nullable=False, default="viewer", server_default="viewer")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)


class ProjectModel(Base):
    __tablename__ = "projects"

    prid: Mapped[str] = mapped_column(
        String, primary_key=True, index=True,
        default=lambda: uuid.uuid4().hex[:8])
    wsid: Mapped[str] = mapped_column(
        String,
        ForeignKey("workspaces.wsid", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(
        String, nullable=False, index=True, default="Untitled Project")
    description: Mapped[str] = mapped_column(
        Text, nullable=False, default="")
    # ISO-8601 strings; keep the timezone offset that DateTime would lose.
    origin: Mapped[str] = mapped_column(String, nullable=False)
    ddl: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    events_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]")
    workers_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]")
    worker_mode: Mapped[str] = mapped_column(
        String, nullable=False, default="infinite",
        server_default="infinite")
    worker_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default="2")
    single_worker_id: Mapped[Optional[str]] = mapped_column(
        String, nullable=True)
    active_worker_ids_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]")
    capability_mode: Mapped[str] = mapped_column(
        String, nullable=False, default="fallback",
        server_default="fallback")
    deadline_mode: Mapped[str] = mapped_column(
        String, nullable=False, default="soft",
        server_default="soft")
    skip_weekends: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0")
    holidays_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]")
    holiday_ranges_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]")
    categories_json: Mapped[str] = mapped_column(
        Text, nullable=False, default="[]", server_default="[]")
    default_holidays: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0")
    timezone_mode: Mapped[str] = mapped_column(
        String, nullable=False, default="iana", server_default="iana")
    timezone: Mapped[str] = mapped_column(
        String, nullable=False, default="Asia/Shanghai",
        server_default="Asia/Shanghai")
    utc_offset_minutes: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True)
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow, onupdate=_utcnow)

    workspace: Mapped["WorkspaceModel"] = relationship(
        back_populates="projects")


class ProjectRevisionModel(Base):
    __tablename__ = "project_revisions"
    __table_args__ = (UniqueConstraint("prid", "version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    prid: Mapped[str] = mapped_column(
        String, ForeignKey("projects.prid", ondelete="CASCADE"),
        nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=_utcnow)


# ---------- migration helpers ----------
def _default_workspace_id(conn: Connection) -> str:
    """Return the oldest workspace id, creating one when the table is empty."""
    row = conn.execute(text(
        "SELECT wsid FROM workspaces ORDER BY created_at LIMIT 1")).first()
    if row is not None:
        return str(row[0])

    wsid = uuid.uuid4().hex[:8]
    conn.execute(
        text(
            "INSERT INTO workspaces (wsid, name, description, created_at) "
            "VALUES (:wsid, :name, :description, :created_at)"
        ),
        {
            "wsid": wsid,
            "name": "My Workspace",
            "description": "",
            "created_at": _utcnow().isoformat(sep=" "),
        },
    )
    return wsid


def _migrate_legacy_projects(conn: Connection) -> None:
    """Rebuild the early dev schema (INTEGER prid) without losing rows."""
    # Creates the workspaces table (and projects on a fresh database).
    Base.metadata.create_all(bind=conn)

    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return

    cols = {c["name"]: c for c in inspector.get_columns("projects")}
    prid_col = cols.get("prid")
    if prid_col is None or isinstance(prid_col["type"], String):
        return

    conn.execute(text("ALTER TABLE projects RENAME TO projects_legacy"))
    # Legacy indexes keep their names after the rename and would collide with
    # the new table's indexes.
    for index in inspect(conn).get_indexes("projects_legacy"):
        name = index.get("name")
        if name:
            conn.execute(text(f'DROP INDEX IF EXISTS "{name}"'))

    Base.metadata.create_all(bind=conn)
    default_wsid = _default_workspace_id(conn)

    updated = "updated_at" if "updated_at" in cols else ":now"
    origin = "origin" if "origin" in cols else ":default_origin"
    ddl = "ddl" if "ddl" in cols else "NULL"
    events = "events_json" if "events_json" in cols else "'[]'"
    title = "title" if "title" in cols else "'Untitled Project'"
    description = "description" if "description" in cols else "''"

    conn.execute(text(f"""
        INSERT INTO projects (
            prid, wsid, title, description, origin, ddl, events_json,
            workers_json, created_at, updated_at
        )
        SELECT
            'p' || CAST(prid AS TEXT),
            :wsid,
            COALESCE({title}, 'Untitled Project'),
            COALESCE({description}, ''),
            COALESCE({origin}, :default_origin),
            {ddl},
            COALESCE({events}, '[]'),
            '[]',
            COALESCE({updated}, :now),
            COALESCE({updated}, :now)
        FROM projects_legacy
    """), {
        "wsid": default_wsid,
        "default_origin": DEFAULT_ORIGIN.isoformat(),
        # A string avoids SQLAlchemy's deprecated raw-SQLite datetime adapter.
        "now": _utcnow().isoformat(sep=" "),
    })
    conn.execute(text("DROP TABLE projects_legacy"))


def _add_wsid_column(conn: Connection) -> None:
    """Attach the workspace foreign key to a pre-workspace projects table."""
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return

    columns = {c["name"] for c in inspector.get_columns("projects")}
    if "wsid" in columns:
        return

    conn.execute(text("ALTER TABLE projects ADD COLUMN wsid VARCHAR"))
    if conn.execute(text("SELECT COUNT(*) FROM projects")).scalar_one():
        default_wsid = _default_workspace_id(conn)
        conn.execute(
            text("UPDATE projects SET wsid = :wsid WHERE wsid IS NULL"),
            {"wsid": default_wsid},
        )
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_projects_wsid ON projects (wsid)"))


def _add_workers_column(conn: Connection) -> None:
    """Attach the team roster column to pre-team projects tables."""
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return

    columns = {c["name"] for c in inspector.get_columns("projects")}
    if "workers_json" in columns:
        return

    conn.execute(text("ALTER TABLE projects ADD COLUMN workers_json TEXT"))
    conn.execute(text(
        "UPDATE projects SET workers_json = '[]' "
        "WHERE workers_json IS NULL"))


def _add_worker_settings_columns(conn: Connection) -> None:
    """Attach per-project worker mode settings to older project tables."""
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return

    columns = {c["name"] for c in inspector.get_columns("projects")}
    if "worker_mode" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN worker_mode TEXT "
            "NOT NULL DEFAULT 'infinite'"))
    if "worker_count" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN worker_count INTEGER "
            "NOT NULL DEFAULT 2"))
    if "single_worker_id" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN single_worker_id TEXT"))
    if "active_worker_ids_json" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN active_worker_ids_json TEXT "
            "NOT NULL DEFAULT '[]'"))


def _default_org_id(conn: Connection) -> str:
    row = conn.execute(text(
        "SELECT org_id FROM organizations ORDER BY created_at LIMIT 1")).first()
    if row is not None:
        return str(row[0])
    org_id = uuid.uuid4().hex[:8]
    conn.execute(text(
        "INSERT INTO organizations (org_id, name, created_at) "
        "VALUES (:org_id, :name, :now)"),
        {"org_id": org_id, "name": "Default organization",
         "now": _utcnow().isoformat(sep=" ")})
    return org_id


def _add_column_if_missing(conn: Connection, table: str,
                           column: str, definition: str) -> None:
    columns = {c["name"] for c in inspect(conn).get_columns(table)}
    if column not in columns:
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {definition}"))


def _add_organizations(conn: Connection) -> None:
    tables = inspect(conn).get_table_names()
    if "organizations" not in tables:
        return
    org_id = _default_org_id(conn)
    if "users" in tables:
        _add_column_if_missing(conn, "users", "org_id", "TEXT")
        _add_column_if_missing(
            conn, "users", "is_superadmin", "INTEGER NOT NULL DEFAULT 0")
        conn.execute(text(
            "UPDATE users SET org_id = :org WHERE org_id IS NULL"),
            {"org": org_id})
        # Existing administrators become organization superadmins.
        conn.execute(text(
            "UPDATE users SET is_superadmin = TRUE "
            "WHERE is_admin = TRUE AND is_superadmin = FALSE"))
    if "workspaces" in tables:
        _add_column_if_missing(conn, "workspaces", "org_id", "TEXT")
        conn.execute(text(
            "UPDATE workspaces SET org_id = :org WHERE org_id IS NULL"),
            {"org": org_id})
    if "invitations" in tables:
        _add_column_if_missing(conn, "invitations", "org_id", "TEXT")
        conn.execute(text(
            "UPDATE invitations SET org_id = :org WHERE org_id IS NULL"),
            {"org": org_id})
    if "organization_members" in tables:
        conn.execute(text(
            "INSERT INTO organization_members (org_id, user_id, role, created_at) "
            "SELECT org_id, id, 'member', :now FROM users "
            "WHERE org_id IS NOT NULL AND NOT EXISTS ("
            "SELECT 1 FROM organization_members m "
            "WHERE m.org_id = users.org_id AND m.user_id = users.id)"),
            {"now": _utcnow().isoformat(sep=" ")})
    if "user_sessions" in tables:
        _add_column_if_missing(conn, "user_sessions", "active_org_id", "TEXT")
        conn.execute(text(
            "UPDATE user_sessions SET active_org_id = ("
            "SELECT org_id FROM users WHERE users.id = user_sessions.user_id) "
            "WHERE active_org_id IS NULL"))


def _add_user_email_column(conn: Connection) -> None:
    inspector = inspect(conn)
    if "users" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("users")}
    if "email" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN email TEXT"))


def _add_user_mfa_columns(conn: Connection) -> None:
    inspector = inspect(conn)
    if "users" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("users")}
    if "mfa_secret" not in columns:
        conn.execute(text("ALTER TABLE users ADD COLUMN mfa_secret TEXT"))
    if "mfa_enabled" not in columns:
        conn.execute(text(
            "ALTER TABLE users ADD COLUMN mfa_enabled INTEGER "
            "NOT NULL DEFAULT 0"))


def _add_revision_label_column(conn: Connection) -> None:
    inspector = inspect(conn)
    if "project_revisions" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("project_revisions")}
    if "label" not in columns:
        conn.execute(text(
            "ALTER TABLE project_revisions ADD COLUMN label TEXT"))


def _migrate_team_mode(conn: Connection) -> None:
    """Resolve the old named 'custom' mode into Team vs generic Workers N.

    Before Team existed, 'custom' meant named workers whenever the project
    had a roster. Those projects become Team; roster-less ones become the
    explicit generic 'workers' mode.
    """
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("projects")}
    if not {"worker_mode", "workers_json"} <= columns:
        return

    conn.execute(text(
        "UPDATE projects SET worker_mode = 'team' "
        "WHERE worker_mode = 'custom' "
        "AND workers_json IS NOT NULL "
        "AND TRIM(workers_json) NOT IN ('', '[]')"))
    conn.execute(text(
        "UPDATE projects SET worker_mode = 'workers' "
        "WHERE worker_mode = 'custom'"))


def _add_categories_column(conn: Connection) -> None:
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("projects")}
    if "categories_json" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN categories_json TEXT "
            "NOT NULL DEFAULT '[]'"))


def _add_enforcement_columns(conn: Connection) -> None:
    """Attach capability/deadline enforcement settings to projects."""
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("projects")}
    if "capability_mode" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN capability_mode TEXT "
            "NOT NULL DEFAULT 'fallback'"))
    if "deadline_mode" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN deadline_mode TEXT "
            "NOT NULL DEFAULT 'soft'"))


def _add_calendar_columns(conn: Connection) -> None:
    """Attach working-day calendar settings to projects."""
    inspector = inspect(conn)
    if "projects" not in inspector.get_table_names():
        return
    columns = {c["name"] for c in inspector.get_columns("projects")}
    if "skip_weekends" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN skip_weekends INTEGER "
            "NOT NULL DEFAULT 0"))
    if "holidays_json" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN holidays_json TEXT "
            "NOT NULL DEFAULT '[]'"))
    if "holiday_ranges_json" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN holiday_ranges_json TEXT "
            "NOT NULL DEFAULT '[]'"))
    if "default_holidays" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN default_holidays INTEGER "
            "NOT NULL DEFAULT 0"))
    if "timezone_mode" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN timezone_mode TEXT "
            "NOT NULL DEFAULT 'iana'"))
    if "timezone" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN timezone TEXT "
            "NOT NULL DEFAULT 'Asia/Shanghai'"))
    if "utc_offset_minutes" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN utc_offset_minutes INTEGER"))
    if "version" not in columns:
        conn.execute(text(
            "ALTER TABLE projects ADD COLUMN version INTEGER "
            "NOT NULL DEFAULT 1"))


def init_db() -> None:
    with engine.begin() as conn:
        Base.metadata.create_all(bind=conn)
        # The compatibility ALTER statements are SQLite-specific. Postgres
        # deployments use Alembic (Render start command) and must never run
        # these old SQLite migrations.
        if not IS_SQLITE:
            return
        _migrate_legacy_projects(conn)
        _add_wsid_column(conn)
        _add_workers_column(conn)
        _add_worker_settings_columns(conn)
        _add_enforcement_columns(conn)
        _add_calendar_columns(conn)
        _migrate_team_mode(conn)
        _add_revision_label_column(conn)
        _add_user_email_column(conn)
        _add_user_mfa_columns(conn)
        _add_organizations(conn)
        _add_categories_column(conn)


if os.environ.get("DAG_SKIP_INIT_DB", "").lower() not in {"1", "true", "yes"}:
    init_db()
