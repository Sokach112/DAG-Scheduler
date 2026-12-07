"""Persistence helpers for plans and projects.

Plans used by the stateless ``/plan`` endpoints live in memory (they are
short-lived calculation handles). Projects are persisted in SQLite and are
the durable unit saved by the web app.
"""

import json
import uuid
import datetime as dt
from zoneinfo import ZoneInfo
from dataclasses import dataclass
from datetime import datetime, timezone, tzinfo
from typing import Any, Dict, List, Optional

from dag_scheduler import (
    DEFAULT_ORIGIN,
    CPMResult,
    Plan,
    Project,
    Worker,
    Workspace,
)
from dag_scheduler.serializer import (
    events_to_dict,
    plan_from_dict,
)

from sqlalchemy import update

from .db import (
    InvitationModel, MfaChallengeModel, OrganizationMemberModel,
    OrganizationModel, PasswordResetModel, ProjectMemberModel, ProjectModel,
    ProjectRevisionModel, SessionLocal, UserModel, UserSessionModel,
    WorkspaceMemberModel, WorkspaceModel,
)


@dataclass
class PlanSession:
    plan: Plan
    cpm: CPMResult
    created_at: datetime
    user_id: Optional[str] = None


_sessions: Dict[str, PlanSession] = {}


# ---------- transient plan sessions ----------
def put(plan_id: str, session: PlanSession) -> None:
    _sessions[plan_id] = session


def get(plan_id: str) -> Optional[PlanSession]:
    return _sessions.get(plan_id)


def delete(plan_id: str) -> None:
    _sessions.pop(plan_id, None)


def list_sessions() -> List[Dict[str, Any]]:
    """Summary list for GET /plans."""
    return [
        {
            "plan_id": pid,
            "event_count": len(s.plan.events),
            "makespan": s.cpm.makespan,
            "created_at": s.created_at.isoformat(),
            "user_id": s.user_id,
        }
        for pid, s in _sessions.items()
    ]


# ---------- persistent workspaces ----------
def _row_to_workspace(row: WorkspaceModel) -> Workspace:
    return Workspace(
        wsid=row.wsid,
        name=row.name or "My Workspace",
        description=row.description or "",
        org_id=row.org_id,
        created_at=row.created_at,
    )


def get_or_create_default_org() -> Dict:
    with SessionLocal() as session:
        row = session.query(OrganizationModel).order_by(
            OrganizationModel.created_at, OrganizationModel.org_id).first()
        if row is None:
            row = OrganizationModel(name="Default organization")
            session.add(row)
            session.commit()
            session.refresh(row)
        return {
            "org_id": row.org_id,
            "name": row.name,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }


def list_organizations() -> List[Dict]:
    with SessionLocal() as session:
        rows = session.query(OrganizationModel).order_by(
            OrganizationModel.created_at).all()
        return [
            {"org_id": row.org_id, "name": row.name,
             "created_at": row.created_at.isoformat() if row.created_at else None}
            for row in rows
        ]


def create_organization(name: str) -> Dict:
    with SessionLocal() as session:
        row = OrganizationModel(name=name.strip() or "Organization")
        session.add(row)
        session.commit()
        session.refresh(row)
        return {"org_id": row.org_id, "name": row.name}


def create_workspace(workspace: Workspace,
                     org_id: Optional[str] = None) -> Workspace:
    """Insert a new workspace and return the persisted version."""
    target_org = workspace.org_id or org_id or get_or_create_default_org()["org_id"]
    with SessionLocal() as session:
        row = WorkspaceModel(
            wsid=workspace.wsid or uuid.uuid4().hex[:8],
            name=workspace.name or "My Workspace",
            description=workspace.description or "",
            org_id=target_org,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _row_to_workspace(row)


def get_workspace(wsid: str) -> Optional[Workspace]:
    with SessionLocal() as session:
        row = session.get(WorkspaceModel, wsid)
        return _row_to_workspace(row) if row else None


def list_workspaces(org_id: Optional[str] = None) -> List[Workspace]:
    with SessionLocal() as session:
        query = session.query(WorkspaceModel)
        if org_id is not None:
            query = query.filter(WorkspaceModel.org_id == org_id)
        rows = query.order_by(
            WorkspaceModel.created_at, WorkspaceModel.wsid).all()
        return [_row_to_workspace(row) for row in rows]


def update_workspace(workspace: Workspace) -> Optional[Workspace]:
    """Update name/description. Returns None if the workspace is missing."""
    with SessionLocal() as session:
        row = session.get(WorkspaceModel, workspace.wsid)
        if row is None:
            return None
        row.name = workspace.name or "My Workspace"
        row.description = workspace.description or ""
        session.commit()
        session.refresh(row)
        return _row_to_workspace(row)


def delete_workspace(wsid: str) -> bool:
    """Delete a workspace and all of its projects (ORM cascade)."""
    with SessionLocal() as session:
        row = session.get(WorkspaceModel, wsid)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


def get_or_create_default_workspace(org_id: Optional[str] = None) -> Workspace:
    """Return the oldest workspace in an org, creating one if needed."""
    target_org = org_id or get_or_create_default_org()["org_id"]
    with SessionLocal() as session:
        row = session.query(WorkspaceModel).filter_by(
            org_id=target_org).order_by(
            WorkspaceModel.created_at, WorkspaceModel.wsid).first()
        if row is None:
            row = WorkspaceModel(
                name="My Workspace", description="", org_id=target_org)
            session.add(row)
            session.commit()
            session.refresh(row)
        return _row_to_workspace(row)


# ---------- persistent projects ----------
def _events_json(project: Project) -> str:
    """Serialize only the persisted event fields."""
    plan = project.to_plan()
    return json.dumps(events_to_dict(plan.events), ensure_ascii=False)


def _workers_json(project: Project) -> str:
    return json.dumps([
        {"wid": worker.wid, "name": worker.name}
        for worker in (project.workers or [])
    ], ensure_ascii=False)


def _active_worker_ids_json(project: Project) -> str:
    return json.dumps(list(project.active_worker_ids or []),
                      ensure_ascii=False)


def _holidays_json(project: Project) -> str:
    return json.dumps(list(project.holidays or []), ensure_ascii=False)


def _holiday_ranges_json(project: Project) -> str:
    return json.dumps(
        list(project.holiday_ranges or []), ensure_ascii=False)


def _categories_json(project: Project) -> str:
    return json.dumps(
        list(project.categories or []), ensure_ascii=False)


def _json_list(value: Optional[str]) -> List[Any]:
    try:
        data = json.loads(value or "[]")
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _to_datetime(value: str | datetime | None) -> Optional[datetime]:
    """Accept ISO strings (current schema) and datetimes (old schema)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value)


def _aware(value: Optional[datetime]) -> Optional[datetime]:
    """SQLite DateTime columns return naive values; older rows may be naive."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=DEFAULT_ORIGIN.tzinfo)
    return value


def _row_to_project(row: ProjectModel) -> Project:
    origin = _aware(_to_datetime(row.origin)) or DEFAULT_ORIGIN
    ddl = _aware(_to_datetime(row.ddl))
    raw_workers = json.loads(row.workers_json or "[]")
    workers = [
        Worker(wid=item["wid"], name=item["name"])
        for item in raw_workers
        if item.get("wid") and item.get("name")
    ]
    raw_active = json.loads(row.active_worker_ids_json or "[]")
    active_worker_ids = [
        item for item in raw_active if isinstance(item, str)]
    raw_holidays = json.loads(row.holidays_json or "[]")
    holidays = [item for item in raw_holidays if isinstance(item, str)]
    raw_ranges = json.loads(row.holiday_ranges_json or "[]")
    holiday_ranges = [
        item for item in raw_ranges
        if isinstance(item, dict) and item.get("start") and item.get("end")
    ]
    raw_events = json.loads(row.events_json or "[]")
    if raw_events:
        plan = plan_from_dict({
            "version": 1,
            "origin": origin.isoformat(),
            "events": raw_events,
        })
        events = plan.events
    else:
        events = []
    return Project(
        prid=row.prid,
        title=row.title or "Untitled Project",
        wsid=row.wsid,
        description=row.description or "",
        origin=origin,
        ddl=ddl,
        events=events,
        created_at=row.created_at,
        updated_at=row.updated_at,
        workers=workers,
        worker_mode=row.worker_mode or "infinite",
        worker_count=row.worker_count or 2,
        single_worker_id=row.single_worker_id,
        active_worker_ids=active_worker_ids,
        capability_mode=row.capability_mode or "fallback",
        deadline_mode=row.deadline_mode or "soft",
        skip_weekends=bool(row.skip_weekends),
        holidays=holidays,
        holiday_ranges=holiday_ranges,
        default_holidays=bool(row.default_holidays),
        timezone_mode=row.timezone_mode or "iana",
        timezone=row.timezone or "Asia/Shanghai",
        utc_offset_minutes=row.utc_offset_minutes,
        categories=_json_list(row.categories_json),
        version=row.version or 1,
    )


def create_project(project: Project) -> Project:
    """Insert a new project and return the persisted version.

    A project without a workspace is attached to the default workspace so
    the existing single-project API keeps working before the workspace UI
    lands.
    """
    wsid = project.wsid or get_or_create_default_workspace().wsid
    project.wsid = wsid
    with SessionLocal() as session:
        row = ProjectModel(
            prid=project.prid,
            wsid=wsid,
            title=project.title,
            description=project.description,
            origin=project.resolved_origin().isoformat(),
            ddl=project.ddl.isoformat() if project.ddl else None,
            events_json=_events_json(project),
            workers_json=_workers_json(project),
            worker_mode=project.worker_mode,
            worker_count=project.worker_count,
            single_worker_id=project.single_worker_id,
            active_worker_ids_json=_active_worker_ids_json(project),
            capability_mode=project.capability_mode,
            deadline_mode=project.deadline_mode,
            skip_weekends=project.skip_weekends,
            holidays_json=_holidays_json(project),
            holiday_ranges_json=_holiday_ranges_json(project),
            categories_json=_categories_json(project),
            default_holidays=project.default_holidays,
            timezone_mode=project.timezone_mode,
            timezone=project.timezone,
            utc_offset_minutes=project.utc_offset_minutes,
            version=1,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _row_to_project(row)


def get_project(prid: str) -> Optional[Project]:
    with SessionLocal() as session:
        row = session.get(ProjectModel, prid)
        return _row_to_project(row) if row else None


def list_projects(wsid: Optional[str] = None) -> List[Project]:
    """List projects, optionally restricted to one workspace."""
    with SessionLocal() as session:
        query = session.query(ProjectModel)
        if wsid is not None:
            query = query.filter(ProjectModel.wsid == wsid)
        rows = query.order_by(ProjectModel.updated_at.desc()).all()
        return [_row_to_project(row) for row in rows]


def update_project(project: Project, expected_version: int
                   ) -> Optional[Project]:
    """Atomically update a project if its version still matches.

    Returns None for a missing project or a stale version.
    """
    with SessionLocal() as session:
        stmt = (
            update(ProjectModel)
            .where(
                ProjectModel.prid == project.prid,
                ProjectModel.version == expected_version,
            )
            .values(
                wsid=project.wsid,
                title=project.title,
                description=project.description,
                origin=project.resolved_origin().isoformat(),
                ddl=project.ddl.isoformat() if project.ddl else None,
                events_json=_events_json(project),
                workers_json=_workers_json(project),
                worker_mode=project.worker_mode,
                worker_count=project.worker_count,
                single_worker_id=project.single_worker_id,
                active_worker_ids_json=_active_worker_ids_json(project),
                capability_mode=project.capability_mode,
                deadline_mode=project.deadline_mode,
                skip_weekends=project.skip_weekends,
                holidays_json=_holidays_json(project),
                holiday_ranges_json=_holiday_ranges_json(project),
                categories_json=_categories_json(project),
                default_holidays=project.default_holidays,
                timezone_mode=project.timezone_mode,
                timezone=project.timezone,
                utc_offset_minutes=project.utc_offset_minutes,
                version=ProjectModel.version + 1,
                updated_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        result = session.execute(stmt)
        if int(getattr(result, "rowcount", 0)) == 0:
            session.rollback()
            return None
        session.commit()
        row = session.get(ProjectModel, project.prid)
        return _row_to_project(row) if row else None


def _snapshot_timezone(snapshot: Dict) -> tzinfo:
    mode = snapshot.get("timezone_mode", "iana")
    if mode == "fixed":
        return dt.timezone(dt.timedelta(
            minutes=snapshot.get("utc_offset_minutes") or 0))
    try:
        return ZoneInfo(snapshot.get("timezone") or "Asia/Shanghai")
    except Exception:
        assert DEFAULT_ORIGIN.tzinfo is not None
        return DEFAULT_ORIGIN.tzinfo


def _project_snapshot(project: Project) -> Dict:
    plan = project.to_plan()
    return {
        "prid": project.prid,
        "wsid": project.wsid,
        "title": project.title,
        "description": project.description,
        "origin": plan.origin.isoformat(),
        "ddl": project.ddl.isoformat() if project.ddl else None,
        "events": events_to_dict(plan.events),
        "workers": [
            {"wid": worker.wid, "name": worker.name}
            for worker in (project.workers or [])
        ],
        "worker_mode": project.worker_mode,
        "worker_count": project.worker_count,
        "single_worker_id": project.single_worker_id,
        "active_worker_ids": list(project.active_worker_ids or []),
        "capability_mode": project.capability_mode,
        "deadline_mode": project.deadline_mode,
        "timezone_mode": project.timezone_mode,
        "timezone": project.timezone,
        "utc_offset_minutes": project.utc_offset_minutes,
        "skip_weekends": project.skip_weekends,
        "holidays": list(project.holidays or []),
        "holiday_ranges": list(project.holiday_ranges or []),
        "categories": list(project.categories or []),
        "default_holidays": project.default_holidays,
        "version": project.version,
    }


REVISION_LIMIT = 10


def project_export_payload(project: Project) -> Dict:
    """Portable project JSON with its project ID."""
    snapshot = _project_snapshot(project)
    # The workspace ID lives in the workspace manifest; a standalone project
    # export only needs the project ID.
    snapshot.pop("wsid", None)
    snapshot.pop("version", None)
    return {
        "format": "dag-scheduler-project",
        "schema_version": 1,
        "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "project": snapshot,
    }


def record_revision(project: Project, label: Optional[str] = None) -> None:
    snapshot = _project_snapshot(project)
    with SessionLocal() as session:
        existing = session.query(ProjectRevisionModel).filter_by(
            prid=project.prid, version=project.version).first()
        if existing:
            if label is not None:
                existing.label = label
        else:
            session.add(ProjectRevisionModel(
                prid=project.prid,
                version=project.version,
                snapshot_json=json.dumps(snapshot, ensure_ascii=False),
                label=label,
            ))
        session.flush()
        rows = session.query(ProjectRevisionModel).filter_by(
            prid=project.prid).order_by(
            ProjectRevisionModel.version.desc()).all()
        for old in rows[REVISION_LIMIT:]:
            session.delete(old)
        session.commit()


def list_revisions(prid: str) -> List[Dict]:
    with SessionLocal() as session:
        rows = session.query(ProjectRevisionModel).filter_by(
            prid=prid).order_by(
            ProjectRevisionModel.version.desc()).all()
        for old in rows[REVISION_LIMIT:]:
            session.delete(old)
        if len(rows) > REVISION_LIMIT:
            session.commit()
        rows = rows[:REVISION_LIMIT]
    result = []
    for row in rows:
        try:
            snapshot = json.loads(row.snapshot_json)
        except Exception:
            continue
        result.append({
            "id": row.id,
            "label": row.label,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "title": snapshot.get("title", ""),
            "event_count": len(snapshot.get("events", [])),
            "wsid": snapshot.get("wsid"),
        })
    return result


def update_revision_label(prid: str, revision_id: int,
                          label: str) -> bool:
    with SessionLocal() as session:
        row = session.query(ProjectRevisionModel).filter_by(
            prid=prid, id=revision_id).first()
        if row is None:
            return False
        row.label = label
        session.commit()
        return True


def delete_revision(prid: str, revision_id: int) -> bool:
    with SessionLocal() as session:
        row = session.query(ProjectRevisionModel).filter_by(
            prid=prid, id=revision_id).first()
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


def get_revision(prid: str, revision_id: int) -> Optional[Dict]:
    with SessionLocal() as session:
        row = session.query(ProjectRevisionModel).filter_by(
            prid=prid, id=revision_id).first()
        if row is None:
            return None
        return json.loads(row.snapshot_json)


def project_from_snapshot(snapshot: Dict, prid: str) -> Project:
    tz = _snapshot_timezone(snapshot)
    origin = dt.datetime.fromisoformat(snapshot["origin"])
    plan = plan_from_dict(
        {
            "version": 1,
            "origin": snapshot["origin"],
            "events": snapshot.get("events", []),
        },
        skip_weekends=bool(snapshot.get("skip_weekends")),
        holidays=list(snapshot.get("holidays") or []),
        holiday_ranges=list(snapshot.get("holiday_ranges") or []),
        default_holidays=bool(snapshot.get("default_holidays")),
        timezone=tz,
    )
    workers = [
        Worker(wid=item["wid"], name=item["name"])
        for item in snapshot.get("workers", [])
        if item.get("wid") and item.get("name")
    ]
    ddl_value = snapshot.get("ddl")
    return Project(
        prid=prid,
        title=snapshot.get("title") or "Untitled Project",
        wsid=snapshot.get("wsid"),
        description=snapshot.get("description") or "",
        origin=origin,
        ddl=dt.datetime.fromisoformat(ddl_value) if ddl_value else None,
        events=plan.events,
        workers=workers,
        worker_mode=snapshot.get("worker_mode", "infinite"),
        worker_count=int(snapshot.get("worker_count") or 2),
        single_worker_id=snapshot.get("single_worker_id"),
        active_worker_ids=list(snapshot.get("active_worker_ids") or []),
        capability_mode=snapshot.get("capability_mode", "fallback"),
        deadline_mode=snapshot.get("deadline_mode", "soft"),
        timezone_mode=snapshot.get("timezone_mode", "iana"),
        timezone=snapshot.get("timezone", "Asia/Shanghai"),
        utc_offset_minutes=snapshot.get("utc_offset_minutes"),
        skip_weekends=bool(snapshot.get("skip_weekends")),
        holidays=list(snapshot.get("holidays") or []),
        holiday_ranges=list(snapshot.get("holiday_ranges") or []),
        categories=list(snapshot.get("categories") or []),
        default_holidays=bool(snapshot.get("default_holidays")),
        version=int(snapshot.get("version") or 1),
    )


def delete_project(prid: str) -> bool:
    with SessionLocal() as session:
        row = session.get(ProjectModel, prid)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


# ---------- users, sessions, workspace membership ----------

def _user_dict(row: UserModel) -> Dict:
    return {
        "id": row.id,
        "username": row.username,
        "display_name": row.display_name or row.username,
        "email": row.email,
        "org_id": row.org_id,
        "is_admin": bool(row.is_admin),
        "is_superadmin": bool(row.is_superadmin),
        "mfa_enabled": bool(row.mfa_enabled),
        "is_active": bool(row.is_active),
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def has_users() -> bool:
    with SessionLocal() as session:
        return session.query(UserModel.id).first() is not None


def create_user(username: str, display_name: str, password_hash: str,
                is_admin: bool = False, email: Optional[str] = None,
                org_id: Optional[str] = None,
                is_superadmin: bool = False) -> Dict:
    target_org = org_id or get_or_create_default_org()["org_id"]
    with SessionLocal() as session:
        row = UserModel(
            username=username,
            display_name=display_name or username,
            email=(email or None),
            org_id=target_org,
            is_superadmin=is_superadmin,
            password_hash=password_hash,
            is_admin=is_admin,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        if target_org:
            add_org_member(target_org, row.id, "member")
        return _user_dict(row)


def get_user(user_id: str) -> Optional[Dict]:
    with SessionLocal() as session:
        row = session.get(UserModel, user_id)
        return _user_dict(row) if row else None


def get_user_by_username(username: str) -> Optional[Dict]:
    with SessionLocal() as session:
        row = session.query(UserModel).filter_by(
            username=username).first()
        if row is None:
            return None
        result = _user_dict(row)
        result["password_hash"] = row.password_hash
        return result


def get_user_by_email(email: str) -> Optional[Dict]:
    with SessionLocal() as session:
        row = session.query(UserModel).filter_by(
            email=email.strip().lower()).first()
        if row is None:
            return None
        result = _user_dict(row)
        result["password_hash"] = row.password_hash
        return result


def list_users(org_id: Optional[str] = None) -> List[Dict]:
    with SessionLocal() as session:
        query = session.query(UserModel)
        if org_id is not None:
            query = query.filter(UserModel.org_id == org_id)
        rows = query.order_by(UserModel.created_at.asc()).all()
        return [_user_dict(row) for row in rows]


def set_user_password(user_id: str, password_hash: str) -> bool:
    with SessionLocal() as session:
        row = session.get(UserModel, user_id)
        if row is None:
            return False
        row.password_hash = password_hash
        session.commit()
        return True


def create_session(user_id: str, token_hash: str,
                   expires_at: datetime,
                   active_org_id: Optional[str] = None) -> None:
    with SessionLocal() as session:
        session.add(UserSessionModel(
            id=token_hash,
            user_id=user_id,
            active_org_id=active_org_id,
            expires_at=expires_at,
        ))
        session.commit()


def update_session_org(token_hash: str, org_id: str) -> bool:
    with SessionLocal() as session:
        row = session.get(UserSessionModel, token_hash)
        if row is None:
            return False
        row.active_org_id = org_id
        session.commit()
        return True


def get_user_by_session(token_hash: str) -> Optional[Dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.query(UserSessionModel).filter(
            UserSessionModel.id == token_hash,
            UserSessionModel.expires_at > now,
        ).first()
        if row is None:
            return None
        user = session.get(UserModel, row.user_id)
        if user is None or not user.is_active:
            return None
        row.last_seen_at = now
        session.commit()
        result = _user_dict(user)
        result["active_org_id"] = row.active_org_id or user.org_id
        return result


def delete_session(token_hash: str) -> None:
    with SessionLocal() as session:
        row = session.get(UserSessionModel, token_hash)
        if row is not None:
            session.delete(row)
            session.commit()


def add_workspace_member(wsid: str, user_id: str, role: str = "editor"
                         ) -> None:
    with SessionLocal() as session:
        row = session.query(WorkspaceMemberModel).filter_by(
            wsid=wsid, user_id=user_id).first()
        if row is None:
            row = WorkspaceMemberModel(
                wsid=wsid, user_id=user_id, role=role)
            session.add(row)
        else:
            row.role = role
        session.commit()


def get_workspace_role(wsid: str, user_id: str) -> Optional[str]:
    with SessionLocal() as session:
        row = session.query(WorkspaceMemberModel).filter_by(
            wsid=wsid, user_id=user_id).first()
        return row.role if row else None


def list_workspace_members(wsid: str) -> List[Dict]:
    with SessionLocal() as session:
        rows = session.query(WorkspaceMemberModel, UserModel).join(
            UserModel, UserModel.id == WorkspaceMemberModel.user_id
        ).filter(
            WorkspaceMemberModel.wsid == wsid
        ).order_by(UserModel.display_name.asc()).all()
        return [
            {
                **_user_dict(user),
                "role": member.role,
            }
            for member, user in rows
        ]


def update_workspace_member(wsid: str, user_id: str, role: str) -> bool:
    with SessionLocal() as session:
        row = session.query(WorkspaceMemberModel).filter_by(
            wsid=wsid, user_id=user_id).first()
        if row is None:
            return False
        row.role = role
        session.commit()
        return True


def remove_workspace_member(wsid: str, user_id: str) -> bool:
    with SessionLocal() as session:
        row = session.query(WorkspaceMemberModel).filter_by(
            wsid=wsid, user_id=user_id).first()
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


def workspace_ids_for_user(user_id: str) -> List[str]:
    with SessionLocal() as session:
        rows = session.query(WorkspaceMemberModel.wsid).filter_by(
            user_id=user_id).all()
        return [row[0] for row in rows]


def assign_all_workspaces(user_id: str, role: str = "owner") -> None:
    with SessionLocal() as session:
        wsids = [row[0] for row in session.query(WorkspaceModel.wsid).all()]
        for wsid in wsids:
            exists = session.query(WorkspaceMemberModel).filter_by(
                wsid=wsid, user_id=user_id).first()
            if exists is None:
                session.add(WorkspaceMemberModel(
                    wsid=wsid, user_id=user_id, role=role))
        session.commit()


def update_user(user_id: str, *, display_name: Optional[str] = None,
                email: Optional[str] = None,
                is_active: Optional[bool] = None,
                is_admin: Optional[bool] = None) -> Optional[Dict]:
    with SessionLocal() as session:
        row = session.get(UserModel, user_id)
        if row is None:
            return None
        if display_name is not None:
            row.display_name = display_name
        if email is not None:
            row.email = email.strip().lower() or None
        if is_active is not None:
            row.is_active = is_active
        if is_admin is not None:
            row.is_admin = is_admin
        session.commit()
        session.refresh(row)
        return _user_dict(row)


def delete_user_sessions(user_id: str) -> None:
    with SessionLocal() as session:
        session.query(UserSessionModel).filter_by(
            user_id=user_id).delete()
        session.commit()


def create_password_reset(user_id: str, token_hash: str,
                          expires_at: datetime) -> None:
    with SessionLocal() as session:
        session.add(PasswordResetModel(
            id=token_hash, user_id=user_id, expires_at=expires_at))
        session.commit()


def get_password_reset(token_hash: str) -> Optional[Dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.get(PasswordResetModel, token_hash)
        if row is None or row.used_at is not None or row.expires_at <= now:
            return None
        user = session.get(UserModel, row.user_id)
        if user is None or not user.is_active:
            return None
        return {"user_id": user.id, "username": user.username,
                "email": user.email}


def consume_password_reset(token_hash: str, password_hash: str) -> bool:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.get(PasswordResetModel, token_hash)
        if row is None or row.used_at is not None or row.expires_at <= now:
            return False
        user = session.get(UserModel, row.user_id)
        if user is None or not user.is_active:
            return False
        user.password_hash = password_hash
        row.used_at = now
        session.query(UserSessionModel).filter_by(
            user_id=user.id).delete()
        session.commit()
        return True


def create_invitation(email: str, invited_by: str, workspace_ids: List[str],
                      role: str, token_hash: str, expires_at: datetime,
                      org_id: Optional[str] = None) -> Dict:
    with SessionLocal() as session:
        row = InvitationModel(
            id=token_hash,
            email=email.strip().lower(),
            invited_by=invited_by,
            org_id=org_id,
            workspace_ids_json=json.dumps(workspace_ids),
            role=role,
            expires_at=expires_at,
        )
        session.add(row)
        session.commit()
        session.refresh(row)
        return _invitation_dict(row)


def _invitation_dict(row: InvitationModel) -> Dict:
    try:
        workspace_ids = json.loads(row.workspace_ids_json or "[]")
    except Exception:
        workspace_ids = []
    return {
        "id": row.id,
        "email": row.email,
        "org_id": row.org_id,
        "workspace_ids": workspace_ids,
        "role": row.role,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "expires_at": row.expires_at.isoformat() if row.expires_at else None,
        "accepted_at": row.accepted_at.isoformat() if row.accepted_at else None,
    }


def list_invitations() -> List[Dict]:
    with SessionLocal() as session:
        rows = session.query(InvitationModel).order_by(
            InvitationModel.created_at.desc()).limit(200).all()
        return [_invitation_dict(row) for row in rows]


def get_invitation(token_hash: str) -> Optional[Dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.get(InvitationModel, token_hash)
        if (row is None or row.accepted_at is not None
                or row.expires_at <= now):
            return None
        return _invitation_dict(row)


def accept_invitation(token_hash: str, user: Dict) -> bool:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.get(InvitationModel, token_hash)
        if (row is None or row.accepted_at is not None
                or row.expires_at <= now):
            return False
        row.accepted_at = now
        workspace_ids = json.loads(row.workspace_ids_json or "[]")
        for wsid in workspace_ids:
            if session.get(WorkspaceModel, wsid) is None:
                continue
            exists = session.query(WorkspaceMemberModel).filter_by(
                wsid=wsid, user_id=user["id"]).first()
            if exists is None:
                session.add(WorkspaceMemberModel(
                    wsid=wsid, user_id=user["id"], role=row.role))
        session.commit()
        return True


def delete_invitation(invitation_id: str) -> bool:
    with SessionLocal() as session:
        row = session.get(InvitationModel, invitation_id)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


def get_user_mfa_secret(user_id: str) -> Optional[str]:
    with SessionLocal() as session:
        row = session.get(UserModel, user_id)
        return row.mfa_secret if row else None


def set_user_mfa_secret(user_id: str, secret: str) -> bool:
    with SessionLocal() as session:
        row = session.get(UserModel, user_id)
        if row is None:
            return False
        row.mfa_secret = secret
        session.commit()
        return True


def set_user_mfa_enabled(user_id: str, enabled: bool) -> bool:
    with SessionLocal() as session:
        row = session.get(UserModel, user_id)
        if row is None:
            return False
        row.mfa_enabled = enabled
        if not enabled:
            row.mfa_secret = None
        session.commit()
        return True


def create_mfa_challenge(user_id: str, token_hash: str,
                         expires_at: datetime) -> None:
    with SessionLocal() as session:
        session.add(MfaChallengeModel(
            id=token_hash, user_id=user_id, expires_at=expires_at))
        session.commit()


def get_mfa_challenge_user(token_hash: str) -> Optional[Dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.get(MfaChallengeModel, token_hash)
        if row is None or row.used_at is not None or row.expires_at <= now:
            return None
        user = session.get(UserModel, row.user_id)
        if user is None or not user.is_active:
            return None
        return _user_dict(user)


def consume_mfa_challenge(token_hash: str) -> Optional[Dict]:
    now = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
    with SessionLocal() as session:
        row = session.get(MfaChallengeModel, token_hash)
        if row is None or row.used_at is not None or row.expires_at <= now:
            return None
        user = session.get(UserModel, row.user_id)
        if user is None or not user.is_active:
            return None
        row.used_at = now
        session.commit()
        return _user_dict(user)


# ---------- organization and project memberships ----------

def add_org_member(org_id: str, user_id: str, role: str = "member") -> None:
    with SessionLocal() as session:
        row = session.query(OrganizationMemberModel).filter_by(
            org_id=org_id, user_id=user_id).first()
        if row is None:
            session.add(OrganizationMemberModel(
                org_id=org_id, user_id=user_id, role=role))
        else:
            row.role = role
        session.commit()


def get_org_member(org_id: str, user_id: str) -> Optional[str]:
    with SessionLocal() as session:
        row = session.query(OrganizationMemberModel).filter_by(
            org_id=org_id, user_id=user_id).first()
        return row.role if row else None


def org_ids_for_user(user_id: str) -> List[str]:
    with SessionLocal() as session:
        rows = session.query(OrganizationMemberModel.org_id).filter_by(
            user_id=user_id).all()
        return [row[0] for row in rows]


def list_org_members(org_id: str) -> List[Dict]:
    with SessionLocal() as session:
        rows = session.query(OrganizationMemberModel, UserModel).join(
            UserModel, UserModel.id == OrganizationMemberModel.user_id
        ).filter(OrganizationMemberModel.org_id == org_id).all()
        return [
            {**_user_dict(user), "org_role": member.role}
            for member, user in rows
        ]


def add_project_member(prid: str, user_id: str, role: str) -> None:
    with SessionLocal() as session:
        row = session.query(ProjectMemberModel).filter_by(
            prid=prid, user_id=user_id).first()
        if row is None:
            session.add(ProjectMemberModel(
                prid=prid, user_id=user_id, role=role))
        else:
            row.role = role
        session.commit()


def get_project_role(prid: str, user_id: str) -> Optional[str]:
    with SessionLocal() as session:
        row = session.query(ProjectMemberModel).filter_by(
            prid=prid, user_id=user_id).first()
        return row.role if row else None


def list_project_members(prid: str) -> List[Dict]:
    with SessionLocal() as session:
        rows = session.query(ProjectMemberModel, UserModel).join(
            UserModel, UserModel.id == ProjectMemberModel.user_id
        ).filter(ProjectMemberModel.prid == prid).all()
        return [
            {**_user_dict(user), "project_role": member.role}
            for member, user in rows
        ]


def update_project_member(prid: str, user_id: str, role: str) -> bool:
    with SessionLocal() as session:
        row = session.query(ProjectMemberModel).filter_by(
            prid=prid, user_id=user_id).first()
        if row is None:
            return False
        row.role = role
        session.commit()
        return True


def remove_project_member(prid: str, user_id: str) -> bool:
    with SessionLocal() as session:
        row = session.query(ProjectMemberModel).filter_by(
            prid=prid, user_id=user_id).first()
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True
