# DAG Scheduler

**Author: Limitless**

An end-to-end, full-stack DAG scheduling platform with Critical Path Method (CPM),
resource-constrained scheduling, a workspace/project hierarchy, and an interactive
visual console.

The project consists of a pure-Python scheduling engine, a FastAPI backend
(SQLite for local development, PostgreSQL for Render), and a Vue 3 + Tailwind CSS
frontend for managing organizations, workspaces, projects, categories, tasks,
dependencies, and timelines.

## Features

### Workspace system

- Hierarchy: **Organization → Workspace → Project → Category → Task**.
  Category is an interaction/grouping layer; the scheduling engine still receives
  every task in the project.
- Workspaces store only metadata; scheduling data lives on projects.
- Sidebar navigator lists all workspaces and expands the active workspace's projects.
- Workspace cards on the Dashboard include owner-only Edit and Delete actions;
  the sidebar also exposes hover actions.
- Create, rename, and delete workspaces from the sidebar or workspace cards.
- Deleting a workspace cascades to all projects inside it.
- Project count per workspace.
- Superadmins can switch the active organization; users with multiple
  organization memberships see an organization selector.
- Projects can be moved between workspaces via a typed/selectable workspace
  combobox in the project dashboard and the Edit Project modal.
- Unknown workspace names are rejected with a red **“Workspace not found”** warning.
- Deep-link routing: `?wsid=<workspace-id>` and `?wsid=<workspace-id>&prid=<project-id>`.
- Vue Router paths `/`, `/login`, `/setup`, `/forgot`, `/reset`, `/invite`; unauthenticated deep links redirect to login and return after authentication.

### Users, authentication & roles

- Self-service profile editing for display name and email; username is immutable.
- Multi-tenant organizations with workspace/project isolation.
- Existing installations migrate into a **Default organization**; the first
  setup account becomes a superadmin and is assigned ownership of existing
  workspaces.
- Organization admins manage users and workspaces only inside their organization;
  superadmins can create organizations and cross-organization resources.
- First run opens a setup screen.
- Accounts are created by an administrator (invite-only; there is no open signup).
- Server-side sessions use an HttpOnly cookie; passwords are stored with
  PBKDF2-SHA256. In production the frontend proxies `/api/*`, so the session
  cookie is first-party and CORS/third-party-cookie issues are avoided.
- Workspace roles:
  - **Owner**: manage workspace, members, and all projects.
  - **Editor**: create/update/delete projects, checkpoints, imports.
  - **Viewer**: read, export, Gantt, reports, and view checkpoints.
- Project-level roles:
  - **Viewer / Editor** can be granted directly on a project.
  - A project editor grant elevates a workspace viewer to edit that project.
  - A direct project member can access that project without workspace membership.
  - Workspace owners/editors still have full access to every project.
- Project member ACL management is restricted to workspace owners/editors.
- Admins can manage users in their organization, create accounts, invite users,
  reset passwords, disable accounts, and reset MFA.
- Superadmins can create organizations and switch between all organizations.
- The active organization scopes workspaces, projects, users, invitations, and
  admin operations for the session.
- The workspace Members dialog lets owners add users and change roles.
- Email invitations with expiring links; SMTP is optional (links can be copied).
- Self-service password reset by email and admin-issued temporary passwords.
- TOTP MFA with an authenticator app; admins can reset MFA for a locked-out user.
- Generic OIDC SSO when an issuer/client is configured.
- Durable undo queues are scoped by user ID.

### Projects

- Create, rename, edit, and delete projects.
- Per-project start date (`origin`) and target date (`ddl`).
- Auto-save: task changes are persisted through project updates.
- Optimistic concurrency: every project has a version; stale updates receive
  `409 Conflict`.
- **Field-level merge**: on a conflict, the editor merges non-overlapping project
  fields and task fields, lets the user choose mine/theirs per conflict, or
  overwrite with local changes.
- **Durable undo/redo**: left/right arrow buttons (and `Ctrl/Cmd+Z`,
  `Ctrl/Cmd+Shift+Z`, `Ctrl/Cmd+Y`) walk up to 20 edits. The queue is stored in
  the browser per project, so it survives reloads and project switches.
- **Manual checkpoints**: the save icon snapshots the current project as a named
  checkpoint. Checkpoints are only created manually; edits auto-save. The
  Checkpoints modal shows names only (no version numbers), supports rename in a
  dialog, delete, restore, and keeps the 10 most recent checkpoints.
- **Project / workspace import-export**: export a project as JSON (with its
  project ID) or a workspace as a ZIP (workspace ID in the manifest, project IDs
  in each project JSON). Imports preserve those IDs; if an ID already exists, a
  dialog offers **Cancel upload**, **Build new IDs**, or **Replace existing**.
- Project-scoped CPM report, Gantt data, resource schedule, and dependency graph.
- Dashboard with project list, last-updated timestamps, and batch deletion.
- Workspace cards on the home page expose Edit/Delete actions for workspace
  owners.
- Optional default workspace for projects created without a `wsid`.
- Project-level named team roster with stable worker IDs; renaming a worker
  preserves existing task capabilities.
- **Task categories**: projects can group tasks into named categories. Tasks
  carry an optional `category_id`; categories can be created, renamed, deleted,
  collapsed, and tasks can be dragged between them. Uncategorized tasks remain
  supported. Category changes are persisted with the project, included in
  checkpoints/export/import, and participate in conflict merging.
- Categories are an interaction/grouping layer only: they do not add
  dependencies, change durations, or alter CPM/resource scheduling.

### Scheduling engine

- **CPM**: earliest/latest start and finish (`est`/`eft`/`lst`/`lft`), slack,
  critical path, and makespan.
- **Resource-constrained scheduling**: capability-aware list scheduling.
- **Load-balanced assignment**: each task goes to the least-loaded capable free
  worker, so an idle team member is used before adding more work to a busy one.
- **Per-project timezone**: choose a named IANA zone (DST-aware) or a fixed
  UTC offset in 15-minute steps (UTC−10:00 … UTC+14:00). Project inputs,
  calendar day boundaries, Gantt labels, holidays, and deadlines use it.
- **Working calendar**: projects can skip weekends, custom holiday **date ranges**,
  or use the built-in China statutory calendar (2025–2027 official schedules, including
  make-up workdays). CPM, resource scheduling, dependencies, Gantt times, and
  deadlines all use the same calendar. Weekdays are currently full working days.
- **Holiday data coverage metadata**: the API exposes which years/regions have
  statutory data; projects beyond coverage show a warning instead of silently
  pretending statutory holidays are applied.
- **Workers N mode (quick prototype)**: N generic workers, no names. Tasks can
  restrict themselves to specific generic slots (`Worker 0`, `Worker 1`, ...).
- **Team mode (named roster)**: each project can define a named roster; tasks
  list the team members capable of doing them. An empty capability list means
  every active worker.
- **Active team members**: in Team mode choose which roster members are active
  for this scheduling run; names remain saved when they are marked inactive.
- **Both capability sets are independent**: Team capabilities use stable worker
  IDs, Workers N capabilities use worker indices. Switching modes does not
  erase the other configuration.
- **Per-project mode settings**: each project remembers whether it uses
  Infinite, Single, Workers N, or Team, plus its generic count; switching
  projects restores that project's configuration.
- **Team roster is optional and persistent**: switching Team → Workers N → Team
  keeps the saved names.
- **Capability enforcement**: projects choose `fallback` (assign an active
  worker anyway, with a warning) or `strict` (reject the schedule and list the
  tasks that no active worker can perform).
- **Project deadline enforcement**: `soft` shows a warning when the schedule
  finishes after `ddl`; `hard` marks the project infeasible and reports the
  violation. The best-effort timeline is still shown for diagnosis.
- **Overdue analysis**: task deadlines plus the project-wide `ddl`. A task is
  late when its CPM/resource finish exceeds the earlier of its task deadline and
  the project deadline; the report/banner also flags a late project finish.
- **Graph exports**: Mermaid flowchart and Graphviz DOT.
- **What-if analysis** for changing one event's duration.

### Persistence

- Local development uses **SQLite**; production uses **PostgreSQL** via
  `DAG_DATABASE_URL`.
- Workspaces, projects, users, organizations, memberships, sessions, and
  checkpoint metadata are stored with **SQLAlchemy**.
- Project events, workers, holidays, and categories are stored as JSON fields;
  CPM outputs and reports are recomputed on demand.
- PostgreSQL schema changes are managed by **Alembic**; SQLite retains
  automatic compatibility upgrades for local use.
- Database path configurable with `DAG_SCHEDULER_DB` when no SQLAlchemy URL is set.
- Docker Compose mounts a named volume so SQLite data survives container recreation.

### Frontend

- Sidebar-based workspace/project navigator with CRUD actions and hover controls.
- Workspace cards on the Dashboard with owner-only Edit/Delete actions.
- Organization switcher in the sidebar footer for superadmins and multi-org users.
- Task categories: collapsible groups, create/rename/delete, drag tasks between
  groups, and uncategorized tasks.
- Self-service profile dialog for display name and email.
- **Drag-and-drop**: drag a project row in the sidebar onto another workspace,
  or drag a task into another category.
- **Enter to save**: press Enter in a modal form to save (Cmd/Ctrl+Enter from
  multiline textareas).
- **Dashboard** shortcut in the sidebar opens the global Home page with workspace cards.
- Workspace dashboard and project editor views.
- Custom Gantt chart with critical/overdue coloring and mode-aware lanes:
  - **Infinite** shows one row per task.
  - **Single** shows one row per task for readability, even though every task
    still runs on the same single worker.
  - **Workers N** and **Team** show resource lanes (one row per worker).
- Mermaid dependency graph.
- Task editor with description, details, duration (d/h/m), start time, deadline,
  dependency checklists, and capable-worker checkboxes (inactive team members
  are marked).
- Team editor includes an **Active** toggle per member; active choices persist
  per project.
- **Edit team** button appears only in Team mode; the roster editor is opened
  from there, so Workers N/Infinite/Single stay uncluttered.
- Team editor for adding, renaming, and removing named workers; names persist
  across mode switches.
- Mode-aware header statistics: Makespan, Critical, and Overdue.
- Workspace combobox with type-to-filter, keyboard navigation, validation, and
  red warnings for unknown names.
- URL routing and browser back/forward support.

## Architecture & Tech Stack

- **Backend / engine**: Python 3.10+, FastAPI, SQLAlchemy, Pydantic, SQLite
  (local) / PostgreSQL (production), Alembic.
- **Frontend**: Vue 3 (Composition API), Vite, Tailwind CSS, Lucide icons,
  Mermaid.js.
- **Production topology**: Render Static Site with an `/api/*` reverse proxy to
  the Render API service, keeping browser requests same-origin.
- **Topological sorting**: [graphxlib](https://pypi.org/project/graphxlib/).

### Data model

```text
Organization 1 ─── * Workspace 1 ─── * Project 1 ─── * Category
                                        │
                                        ├── * Event (Task) ─── * dependencies
                                        ├── * Worker (named team roster)
                                        ├── * ProjectMember (direct ACL)
                                        └── * ProjectRevision (checkpoints)

User * ─── * Organization (organization_members)
User 1 ─── * UserSession (active_org_id)
```

| Model | Fields |
|---|---|
| `Organization` | `org_id`, `name`, `created_at` |
| `OrganizationMember` | `org_id`, `user_id`, `role`, `created_at` |
| `User` | `id`, `username`, `display_name`, `email`, `password_hash`, `org_id`, `is_admin`, `is_superadmin`, `mfa_enabled`, `is_active`, timestamps |
| `UserSession` | opaque token hash, `user_id`, `active_org_id`, `expires_at`, `last_seen_at` |
| `Workspace` | `wsid`, `name`, `description`, `org_id`, `created_at` |
| `Project` | `prid`, `wsid`, `title`, `description`, `origin`, `ddl`, `events`, `workers`, `worker_mode`, `worker_count`, `active_worker_ids`, `capability_mode`, `deadline_mode`, `timezone_mode`, `timezone`, `utc_offset_minutes`, `skip_weekends`, `holidays`, `holiday_ranges`, `categories`, `default_holidays`, `version`, `created_at`, `updated_at` |
| `Category` | `id`, `name` (stored in the project's `categories` JSON) |
| `ProjectMember` | `prid`, `user_id`, `role` (`viewer` / `editor`) |
| `Worker` | `wid` (stable id), `name` |
| `Event` | `eid`, `description`, `details`, `duration`, `priority`, `start`, `deadline`, `dependencies`, `capable_workers`, `capable_workers_generic`, `category_id`, CPM fields |

- `origin` is the scheduling time base. Every CPM offset is an integer number of
  minutes relative to it.
- `ddl` is the project-level target date. It is persisted, displayed, used as
  the project span on the Gantt, and evaluated as a project-wide overdue deadline.
- Project `report` is derived data and is never persisted.
- `origin` and `ddl` are stored as ISO-8601 strings so timezone offsets are preserved
  in SQLite.
- `Worker.wid` is stable across renames. `Event.capable_workers` stores Team
  worker ids; `Event.capable_workers_generic` stores Workers N indices. An empty
  list in either field means every active worker in that mode is allowed.
- Project workers and categories are persisted as JSON alongside the event JSON.
- `Event.category_id` is optional and references a category id within the same
  project. The scheduler ignores it.
- Per-project worker settings are persisted on the project: `worker_mode`
  (`infinite`/`1`/`workers`/`team`), `worker_count`, `active_worker_ids`,
  `capability_mode` (`fallback`/`strict`), `deadline_mode` (`soft`/`hard`),
  `skip_weekends`, legacy `holidays` dates, `holiday_ranges` periods,
  `default_holidays`, categories, and the timezone configuration. Switching
  projects restores that project's configuration.

## Project Structure

```text
DAG-Scheduler/
├── src/
│   ├── dag_scheduler/          # Pure scheduling engine
│   │   ├── models.py           # Event
│   │   ├── plan.py             # Plan origin/time-coordinate validation
│   │   ├── cpm.py              # Critical Path Method
│   │   ├── parallel.py         # Resource-constrained scheduler
│   │   ├── analysis.py         # Reports, Gantt data, Mermaid/DOT exports
│   │   ├── project.py          # Project domain model
│   │   ├── workspace.py        # Workspace domain model
│   │   ├── worker.py           # Named team member
│   │   ├── work_calendar.py    # Weekend/holiday working-day calendar
│   │   ├── default_holidays.py # Versioned holiday dataset loader
│   │   ├── serializer.py       # Versioned JSON I/O
│   │   └── data/holidays/cn/   # 2025-2027 official China schedules (JSON)
│   └── api/
│       ├── app.py              # FastAPI routes and authorization
│       ├── auth.py             # Password/session/MFA helpers
│       ├── config.py           # Environment configuration
│       ├── db.py               # SQLAlchemy models and SQLite compatibility
│       ├── store.py            # Persistence and membership helpers
│       ├── mailer.py           # Optional SMTP delivery
│       ├── oidc.py             # Generic OIDC/PKCE support
│       └── rate_limit.py       # In-process auth rate limiter
├── migrations/                  # Alembic environment and revisions
├── scripts/
│   ├── create_admin.py         # Create/reset an admin via External DB URL
│   └── migrate_render.py       # Safe Render PostgreSQL migration helper
├── frontend/
│   └── src/
│       ├── App.vue             # Sidebar layout, routing, editor/dashboard state
│       ├── api.ts              # Optional API origin override and cookie fetch
│       ├── utils/
│       │   ├── keyboard.ts     # Enter-to-save rule
│       │   ├── merge.ts        # Project/task conflict merge
│       │   └── timezone.ts     # IANA/fixed-offset conversion helpers
│       └── components/
│           ├── Sidebar.vue
│           ├── HomeView.vue
│           ├── DashboardView.vue
│           ├── AuthView.vue
│           ├── ProjectModal.vue
│           ├── ProjectMembersModal.vue
│           ├── CategoryModal.vue
│           ├── TeamModal.vue
│           ├── WorkspaceModal.vue
│           ├── ProfileModal.vue
│           ├── SecurityModal.vue
│           ├── AdminUsersModal.vue
│           ├── WorkspaceSelect.vue
│           ├── WorkspacePicker.vue
│           ├── TaskSidebar.vue
│           ├── TaskModal.vue
│           ├── GanttView.vue
│           ├── DependencyView.vue
│           └── WorkerModeSelector.vue
└── tests/                      # Pytest suite
```

## Getting Started

### 1. Backend

```bash
git clone https://github.com/Sokach112/DAG-Scheduler.git
cd DAG-Scheduler

python -m venv .venv
source .venv/bin/activate

pip install -e ".[api]"
uvicorn api.app:app --reload
```

The API runs at `http://127.0.0.1:8000`; Swagger UI is at
`http://127.0.0.1:8000/docs`.

By default the SQLite database is created at `src/api/scheduler.db`. To use a
different location:

```bash
DAG_SCHEDULER_DB=/path/to/dag_scheduler.db uvicorn api.app:app --reload
```

### 2. Frontend

In a new terminal:

```bash
cd frontend
npm install
npm run dev
```

The app runs at `http://localhost:5173`. Vite proxies `/api/*` to the backend at
`http://127.0.0.1:8000`, so the frontend calls paths such as `/api/workspaces`
and `/api/projects`.

For a production bundle:

```bash
npm run build
```

### 3. Tests

```bash
pip install pytest pytest-timeout httpx
pytest -q
```

The current suite has **226 backend tests**. They run against a temporary
SQLite database and do not modify the development database. Frontend checks:

```bash
cd frontend
npx vue-tsc --noEmit -p tsconfig.app.json
npm run build
```

## Usage

1. **Create a workspace** with the `+` next to *Workspaces*, or use **New
   Workspace** on the home page. Workspace owners can edit or delete a
   workspace directly from its home-page card.
2. **Create a project** in the active workspace with the `+` next to *Projects*
   or the dashboard's **New Project** button.
3. **Group tasks into categories** when a project has many tasks. Use the
   folder-plus button in the Task List header, then add or drag tasks into
   categories. Categories can be collapsed, renamed, and deleted; deleting one
   moves its tasks to *Uncategorized*. Categories never affect scheduling.
4. **Choose a worker mode** in the editor header:
   - **Infinite** ignores resource limits.
   - **Single** schedules on one generic worker.
   - **Workers N** schedules on N generic workers, for quick prototypes.
   - **Team** schedules using the project's named roster.
   The mode and N are saved **per project**.
5. **In Team mode**, click **Edit team** to add names such as Alice, Bob, and
   Carol. Each name gets a stable worker ID. Use the **Active** checkbox to
   choose who is available this run; switching modes keeps both the roster and
   the active subset.
6. **Add tasks** with durations, start times, deadlines, categories, and
   dependencies. New tasks default to a start of `max(project start, today)` in
   the project timezone, with the project target date as the default deadline.
   - In Team mode, the task editor shows named **Capable workers**.
   - In Workers N/Single mode, it shows `Worker 0..N-1` checkboxes.
   Leaving all unchecked means every active worker can do the task. The two
   capability sets are stored independently.
7. **Configure enforcement** from Project Settings:
   - Capabilities: `Fallback` or `Strict`.
   - Project deadline: `Soft` (warn) or `Hard` (infeasible).
8. **Choose the project timezone** from Project Settings: a named IANA zone
   (DST-aware) or a fixed UTC offset in 15-minute steps. Date inputs and Gantt
   labels use that project timezone, not the browser timezone.
9. **Optional working calendar**: enable **Skip weekends and holidays**, then
   add custom holiday **periods** (start/end) or enable **Use default holidays
   (China statutory, 2025–2027)**. Task durations and dependencies only advance
   through working days; official make-up workdays are honored.
10. **Visualize** the Gantt timeline. Infinite and Single modes use one row per
    task for clarity; Workers N and Team use one row per worker. The Mermaid
    dependency graph remains available for DAG structure.
11. **Move a project** by dragging its sidebar row onto another workspace, or by
    using the Workspace combobox on the dashboard/Edit Project.
12. **Collaborate** using workspace roles and direct project memberships.
    Workspace owners manage the workspace ACL; workspace owners/editors manage
    project ACLs. A project editor grant can elevate a workspace viewer for one
    project. Superadmins can switch the active organization from the sidebar.
13. **Edit your profile** with the person icon in the sidebar footer. Display
    name and email are editable; username is immutable. Password and TOTP MFA
    are under the shield icon.

The URL reflects the active selection:

```text
/                                       home (all workspaces)
/?wsid=<workspace-id>                   workspace dashboard
/?wsid=<workspace-id>&prid=<project-id> project editor
```

## API Reference

These are the backend paths. Through the Vite dev proxy and the Render static-site
proxy they are called with an `/api` prefix, e.g. `/api/workspaces`.

### Authentication

All `/workspaces`, `/projects`, `/plan`, `/users`, `/holidays`, `/admin`, and
`/organizations` endpoints require a session cookie, except the public
`/auth/status`, bootstrap, login, reset, invitation, and OIDC entry points.

| Method | Path | Description |
|---|---|---|
| GET | `/auth/status` | Public setup/authentication status |
| POST | `/auth/bootstrap` | Create the first administrator (only when no users exist) |
| POST | `/auth/login` | Sign in and set the session cookie |
| POST | `/auth/logout` | Clear the session |
| GET | `/auth/me` | Current user, including email and active organization |
| PATCH | `/auth/profile` | Update display name and email |
| POST | `/auth/organization` | Switch the active organization for this session |
| GET | `/organizations` | List organizations available to the current user |
| POST | `/auth/change-password` | Change the current password |
| POST | `/auth/password-reset/request` | Request a reset link (always generic) |
| POST | `/auth/password-reset/confirm` | Consume a reset token |
| POST | `/auth/mfa/setup` | Generate a TOTP secret for the current user |
| POST | `/auth/mfa/enable` | Enable MFA after verifying a code |
| POST | `/auth/mfa/verify` | Complete a login challenge |
| POST | `/auth/mfa/disable` | Disable MFA with the current password |
| GET | `/auth/oidc/status` | Whether SSO is configured |
| GET | `/auth/oidc/login` | Start OIDC authorization |
| GET | `/auth/oidc/callback` | OIDC callback |
| GET | `/users` | Minimal user directory for member pickers |
| GET/POST | `/admin/users` | List or create accounts in the actor's organization (admin only) |
| GET/POST | `/admin/organizations` | List or create organizations (superadmin for create) |
| PATCH | `/admin/users/{user_id}` | Update/deactivate/admin flags |
| POST | `/admin/users/{user_id}/reset-password` | Issue a temporary password |
| POST | `/admin/users/{user_id}/reset-mfa` | Remove MFA from a user |
| GET/POST | `/admin/invitations` | List or create invitations |
| DELETE | `/admin/invitations/{id}` | Revoke an invitation |
| GET | `/auth/invite/{token}` | Public invitation metadata |
| POST | `/auth/invite/accept` | Accept an invitation |
| GET/POST | `/workspaces/{wsid}/members` | List or add workspace members (owner) |
| PATCH/DELETE | `/workspaces/{wsid}/members/{user_id}` | Change role or remove member (owner) |

Rate limiting applies to login, bootstrap, reset, invitation acceptance, and
MFA verification. Auth endpoints are rate-limited per client IP.

### Configuration

| Variable | Purpose |
|---|---|
| `DAG_DATABASE_URL` | Full SQLAlchemy URL; overrides the SQLite path (e.g. `postgresql://...`) |
| `DATABASE_URL` | Render fallback for `DAG_DATABASE_URL` (normalized automatically) |
| `DAG_SCHEDULER_DB` | SQLite file path when `DAG_DATABASE_URL` is unset |
| `DAG_ENV` | `production` enables secure cookies by default |
| `DAG_CORS_ORIGINS` | Comma-separated allowed origins |
| `DAG_COOKIE_SECURE` | Force `Secure` cookies (`1`/`0`) |
| `DAG_COOKIE_SAMESITE` | `lax`, `strict`, or `none`; keep `lax` for same-origin proxy deployments and `none` only for intentional cross-site API access |
| `DAG_SKIP_INIT_DB` | Skip the SQLite compatibility initializer; required for Alembic/PostgreSQL deployments |
| `DAG_TRUST_PROXY` | Trust `X-Forwarded-For` for rate-limit IPs |
| `DAG_RATE_LIMIT` | Enable/disable the in-process limiter |
| `DAG_PUBLIC_BASE_URL` | Frontend base URL used in invitation/reset links |
| `DAG_BOOTSTRAP_TOKEN` | When set, first-run setup requires this token |
| `DAG_SMTP_HOST` / `DAG_SMTP_PORT` / `DAG_SMTP_USERNAME` / `DAG_SMTP_PASSWORD` / `DAG_SMTP_FROM` | Optional email delivery |
| `DAG_OIDC_ISSUER` / `DAG_OIDC_CLIENT_ID` / `DAG_OIDC_CLIENT_SECRET` / `DAG_OIDC_REDIRECT_URI` / `DAG_OIDC_AUTO_CREATE` | Generic OIDC SSO |

When SMTP is not configured, invitation links are returned to the administrator
to copy manually; self-service password reset requires a delivered email.

### Workspaces

| Method | Path | Description |
|---|---|---|
| GET | `/workspaces` | List workspaces with `project_count` |
| POST | `/workspaces` | Create a workspace (`name` required) |
| GET | `/workspaces/{wsid}` | Get one workspace |
| PUT | `/workspaces/{wsid}` | Update name/description |
| DELETE | `/workspaces/{wsid}` | Delete workspace and cascade its projects |

### Projects

| Method | Path | Description |
|---|---|---|
| GET | `/projects?wsid=<wsid>` | List projects, optionally filtered by workspace |
| POST | `/projects` | Create a project; optional `wsid` defaults to the default workspace |
| GET | `/projects/{prid}` | Get project, events, team roster, and computed report |
| PUT | `/projects/{prid}` | Update project; requires the current `version` (stale writes return 409) |
| DELETE | `/projects/{prid}` | Delete a project |
| GET | `/projects/{prid}/report` | Project CPM/overdue report |
| GET | `/projects/{prid}/gantt` | Project Gantt rows |
| GET | `/projects/{prid}/schedule?workers=N` | Workers N schedule using generic capabilities |
| GET | `/projects/{prid}/schedule?worker_ids=alice,bob` | Team schedule using named capabilities |
| GET | `/projects/{prid}/graph?format=mermaid\|dot` | Dependency graph export |
| GET/POST | `/projects/{prid}/members` | List project members / add a direct viewer or editor |
| PATCH/DELETE | `/projects/{prid}/members/{user_id}` | Change or remove a project member |
| GET | `/projects/{prid}/revisions` | List saved checkpoints (name-only metadata) |
| POST | `/projects/{prid}/revisions` | Save the current project as a checkpoint |
| PATCH | `/projects/{prid}/revisions/{revision_id}` | Rename a checkpoint |
| DELETE | `/projects/{prid}/revisions/{revision_id}` | Delete a checkpoint |
| POST | `/projects/{prid}/restore` | Restore a checkpoint using the current project version |
| GET | `/projects/{prid}/export` | Download project JSON |
| POST | `/projects/import?wsid=<wsid>&on_duplicate=cancel\|new\|replace` | Import project JSON, with duplicate-ID strategy |
| GET | `/workspaces/{wsid}/export` | Download workspace ZIP (manifest carries `wsid`) |
| POST | `/workspaces/import?on_duplicate=cancel\|new\|replace` | Import workspace ZIP, with duplicate-ID strategy |
| GET | `/holidays/coverage` | Statutory holiday coverage (region, years, sources) |

Project create/update accepts:

```json
{
  "categories": [
    {"id": "floors", "name": "Flooring"},
    {"id": "furniture", "name": "Furniture"}
  ]
}
```

Tasks reference them with `"category_id": "floors"`. Category names must be
unique within a project, and an event cannot reference an unknown category.
Categories are persisted in the project's `categories` field, not as separate
scheduling nodes.

Example: create a workspace and project.

```bash
curl -X POST http://127.0.0.1:8000/workspaces \
  -H 'Content-Type: application/json' \
  -d '{"name": "Engineering", "description": "Team workspace"}'

curl -X POST http://127.0.0.1:8000/projects \
  -H 'Content-Type: application/json' \
  -d '{
    "wsid": "<wsid>",
    "title": "Website Redesign",
    "origin": "2026-11-23T00:00:00+08:00",
    "ddl": "2026-12-01T18:00:00+08:00",
    "workers": [
      {"wid": "alice", "name": "Alice"},
      {"wid": "bob", "name": "Bob"}
    ],
    "worker_mode": "team",
    "worker_count": 2,
    "events": [
      {
        "eid": "T1",
        "description": "Frontend Development",
        "duration": 120,
        "priority": 1,
        "start": "2026-11-23T00:00:00+08:00",
        "deadline": "2026-11-23T23:59:00+08:00",
        "dependencies": [],
        "capable_workers": ["alice"],
        "capable_workers_generic": [0],
        "category_id": null
      }
    ]
  }'
```

Example: move a project to another workspace.

```bash
curl -X PUT http://127.0.0.1:8000/projects/<prid> \
  -H 'Content-Type: application/json' \
  -d '{"wsid": "<target-wsid>", "version": 1}'
```

The target workspace is validated; an unknown `wsid` returns `404`.

Example: Workers N schedule (generic capabilities).

```bash
curl 'http://127.0.0.1:8000/projects/<prid>/schedule?workers=2'
```

Example: Team schedule (named capabilities).

```bash
curl 'http://127.0.0.1:8000/projects/<prid>/schedule?worker_ids=alice,bob'
```

If a task's capability list has no intersection with the active workers in
that mode, the response always contains a schedule and reports the eids in
`capability_fallbacks`. The Gantt displays a warning for those tasks.

### Transient plan API

The original stateless endpoints remain available for direct calculations and
experimentation. They are backed by an in-memory plan session store.

| Method | Path |
|---|---|
| POST | `/plan` |
| GET | `/plans` |
| GET/DELETE | `/plan/{plan_id}` |
| GET | `/plan/{plan_id}/gantt` |
| GET | `/plan/{plan_id}/report` |
| GET | `/plan/{plan_id}/schedule?workers=N` |
| GET | `/plan/{plan_id}/graph?format=mermaid\|dot` |
| POST | `/plan/{plan_id}/what-if` |

### Error format

HTTP errors are returned as:

```json
{"error": {"status": 400, "detail": "..."}}
```

Validation errors (`422`) keep the structured Pydantic detail list.

### Render deployment

The repository includes `render.yaml`, which creates:

- a Render PostgreSQL database named `dag-scheduler-db`;
- a Docker web service `dag-scheduler`;
- `/health` as the health check;
- `DAG_DATABASE_URL` from the database connection string;
- production cookie/security settings.

The service start command runs migrations before the API:

```bash
export DAG_SKIP_INIT_DB=1; python scripts/migrate_render.py && uvicorn api.app:app --host 0.0.0.0 --port $PORT --workers 1
```

`scripts/migrate_render.py` handles a fresh database, a database partially
initialized by an earlier failed deploy, and old baselines. It detects whether
the membership and category schema is present, stamps the appropriate revision,
then applies any remaining Alembic deltas. Incompatible older schemas fail with
instructions instead of being silently marked current.

The blueprint creates both services and configures:

```text
https://dag-scheduler-frontend.onrender.com
https://dag-scheduler.onrender.com
```

The frontend static service proxies `/api/*` to the API service and includes an
SPA rewrite so `/login` serves `index.html` instead of returning 404. Because the
browser sees the API on the frontend origin, the session cookie is same-origin:
no third-party-cookie blocking and no browser CORS preflight.

Required secret:

```text
DAG_BOOTSTRAP_TOKEN=<one-time setup secret>
```

The API service is expected at:

```text
https://dag-scheduler.onrender.com
```

Set `DAG_BOOTSTRAP_TOKEN` before the first deploy. Without it, the public
`/setup` flow is open until the first administrator account is created.

Set the optional SMTP and OIDC variables if those features are used.

The recommended Render setup is a same-origin API proxy, already configured in
`render.yaml`:

```text
/api/*  →  https://dag-scheduler.onrender.com/*
/*      →  /index.html
```

Leave `VITE_API_BASE_URL` **unset** for this setup. The frontend then calls
`/api/...` on its own origin, Render forwards it to the API, and the session
cookie stays on the frontend origin. This avoids CORS and third-party-cookie
blocking entirely.

If the frontend service already exists outside this blueprint, add both rewrite
rules in the Render Static Site settings and redeploy. Otherwise opening
`/login` directly returns 404 and API calls will not be proxied.

Only set `VITE_API_BASE_URL` when the API is intentionally served from a
separate origin without a proxy. `DAG_CORS_ORIGINS` is still set for direct API
access, but the proxied frontend does not rely on CORS.

**Important:** `onrender.com` is on the public suffix list, so a direct
frontend → API browser request would be cross-site. The `/api/*` rewrite proxy
avoids that: the browser sees the API on the frontend origin, so the session
cookie is first-party.

`render.yaml` still sets:

```text
DAG_COOKIE_SECURE=1
DAG_COOKIE_SAMESITE=none
```

For the proxied deployment this is compatible; if you later serve the frontend
and API under one custom registrable domain, `lax` is preferable. Do not expose
the API directly to a different site without reviewing cookies and CORS.

### If login returns 500

A Render service can run new code against an older database schema. Login can
return `500` after accepting the password because the session insert needs
`user_sessions.active_org_id` and organization membership tables. Authenticated
workspace/project requests can also fail if `projects.categories_json` has not
been migrated yet.

Run the migration locally against the **External Database URL**:

```bash
export DATABASE_URL='postgres://...external-render-url...'
python scripts/migrate_render.py
```

The script applies the membership and category deltas to the old baseline, or
stamps the current baseline when the tables were already created by an earlier
failed deploy. Retry login after it reaches `Database migrations are at head.`

### Create an admin without Render Shell

Render's free tier has no shell, but the External Database URL can be used from
your Mac. Install the PostgreSQL/Alembic extras first:

```bash
pip install -e ".[api,postgres]"
```

Use the **External Database URL** from the Render PostgreSQL dashboard:

```bash
export DATABASE_URL='postgres://...external-render-url...'
python scripts/migrate_render.py
python scripts/create_admin.py \
  --username admin \
  --email admin@example.com \
  --display-name Administrator
```

The script prompts for a password (minimum 8 characters), creates an
organization if needed, creates the user with `is_admin` and `is_superadmin`,
and gives the account owner access to workspaces in that organization.

Use the **username** to sign in, not the email address. To reset an existing
account:

```bash
python scripts/create_admin.py --username admin --reset-password
```

The script only works after the database schema exists. If it reports missing
tables, run `scripts/migrate_render.py` first against the same External URL.

The Render API service must also be running and the frontend must be deployed
with the same-origin `/api/*` proxy. `VITE_API_BASE_URL` is not needed for that
setup; creating a database user alone cannot make the login page reachable.

### PostgreSQL and Alembic

Install the optional PostgreSQL dependencies:

```bash
pip install -e ".[api,postgres]"
```

Point the API at PostgreSQL:

```bash
export DAG_DATABASE_URL="postgresql+psycopg2://user:password@host/dag_scheduler"
# or let Render provide DATABASE_URL
export DAG_ENV=production
uvicorn api.app:app --host 0.0.0.0 --port 8000
```

For a new database, apply the committed baseline migration:

```bash
export DAG_SKIP_INIT_DB=1   # let Alembic own the schema
alembic upgrade head
```

The Alembic scaffold and baseline migration live in `migrations/`. For local
SQLite, the application continues to create/upgrade its schema automatically at
startup. Set `DAG_SKIP_INIT_DB=1` in production if migrations are managed
separately. Render's blueprint sets this automatically.

`DATABASE_URL` is accepted as a fallback for Render's conventional environment
variable. `postgres://` URLs are normalized to `postgresql://` automatically.

## Docker

The Docker image runs the backend API with SQLite on a persistent volume.

```bash
docker compose up -d
docker compose logs -f api
```

```bash
docker compose down
```

The compose file sets:

```text
DAG_SCHEDULER_DB=/app/data/scheduler.db
```

and mounts the named volume `dag-scheduler-data` at `/app/data`. The frontend is
developed/served separately with Vite (or a static host after `npm run build`).

## Known Limitations

### Scheduling

- **Heuristic, not optimal**: tasks use priority + least-loaded list scheduling.
  It spreads work, but does not guarantee the true minimum makespan.
- **Single resource type**: workers only; no machine pools, per-resource
  capacities, shifts, vacations, or working calendars.
- **Team availability is manual**: active/inactive is a project-level choice,
  not per-day availability. There are no shifts, vacations, or working hours yet.
- **Working calendar is whole-day only**: skipping weekends/holidays uses full
  working days. There are no partial shifts, lunch breaks, or per-worker
  calendars. Makespan is measured in calendar time including non-working days.
- **Default statutory data is limited**: built-in public holidays currently
  cover **China 2025–2027** (including make-up workdays). Other years/regions
  need custom ranges. Projects spanning uncovered years show an amber warning;
  no official holidays are invented for those years.
- **Calendar visuals are basic**: the Gantt does not shade weekends/holidays;
  a task spanning a weekend is drawn as one continuous bar.
- **Fallback is still the default**: use Strict mode to block unassignable
  tasks. Strict mode returns a 409 error listing the task IDs, rather than a
  partial schedule.
- **Hard deadline is a verdict, not an optimizer**: a late hard project is
  marked infeasible with a best-effort timeline; the scheduler does not
  automatically shorten tasks or move the deadline.
- **Infinite mode ignores resources**: it uses CPM only, so worker capabilities
  and finite-worker load balancing do not apply.
- **Mode-specific capabilities**: Team capabilities are stable worker IDs;
  Workers N capabilities are positional `Worker 0..N-1`. Lowering N can make a
  generic capability out of range and trigger fallback.
- **One critical chain**: when multiple critical chains exist, `critical_path`
  returns one deterministic chain; use `critical_events` for the full set.

### Collaboration & persistence

- **Organization membership UI is minimal**: superadmins can switch organizations
  and create them in the admin dialog, but there is no dedicated UI for adding an
  existing user to another organization.
- **Project ACL management** is tied to workspace owners/editors. There is no
  project-owner role, and a project editor cannot manage the project ACL.
- **Direct project access lacks a discovery view**: a user with only a direct
  project membership can open the project by URL/API, but there is no
  "Shared with me" list yet.
- **Categories are one-dimensional**: one category per task, no nesting, no
  category-level dependencies, dates, members, or scheduling. Category order is
  creation order.
- **Profile scope**: display name and email only; username and avatar cannot be
  changed, and there is no multi-session/device management UI.
- **Rate limits are in-process**: they reset on restart and are not shared across
  multiple API workers. Use a shared limiter for horizontal scaling.
- **SSO/OIDC account linking** is email-based; there is no admin UI for provider
  configuration. Set environment variables and restart the API.
- **MFA recovery**: there are no recovery codes; an administrator can reset MFA.
- **SQLite / single process**: the default deployment assumes one process.
  Transient `/plan` sessions live in memory and are not shared across workers.
  PostgreSQL is supported through `DAG_DATABASE_URL`; see the Alembic section.
- **Merge scope**: field-level merge is available for the open project editor.
  Dashboard-only conflicts fall back to reload. Task deletions or additions on
  both sides may still require choosing a whole task.
- **Undo queue storage**: the 20-edit queue is durable per browser/project in
  `localStorage`; it does not sync across browsers or devices, and very large
  projects may exceed browser storage quota. Checkpoints are the durable
  server-side history.
- **Checkpoint scale**: each project keeps the 10 most recent manual
  checkpoints. Older checkpoints are pruned when a new one is saved.
- **Import replacement is destructive**: choosing **Replace existing** for a
  workspace deletes that workspace's current projects before importing the ZIP.
  Checkpoints are not included in project/workspace exports.
- **Duplicate IDs require a choice**: importing an ID that already exists
  returns `409` until the client supplies `on_duplicate=new` or
  `on_duplicate=replace`; the UI handles this with a dialog. IDs that are free
  are always preserved, and task/worker references inside projects are unchanged.
- **No trash**: deleting a workspace cascades to its projects, and there is no
  recovery UI.
- **Project-scoped people**: worker rosters and capabilities live on one
  project; there is no shared people directory or cross-project skill matrix.
  Removing a worker can leave task capabilities pointing at a missing ID, which
  triggers fallback.

### UI & interaction

- **Desktop-first**: the sidebar/editor layout is not optimized for small or
  touch screens.
- **Drag-and-drop is limited**: projects can be dragged between workspaces in
  the sidebar, and tasks can be dragged between categories. Touch drag and
  arbitrary ordering are not supported.
- **Enter-to-save scope**: Enter saves modal forms; in multiline textareas it
  inserts a newline, and `Cmd/Ctrl+Enter` saves instead.
- **Named timezone list is a preset**: the UI lists common IANA zones; other
  valid IANA names are accepted by the API but need a UI/data extension.
- **Fixed offsets have no DST**: choosing a fixed UTC offset will not adjust
  automatically for daylight saving. Use a named zone where possible.
- **DST edge inputs**: wall times that are skipped/ambiguous during a DST
  transition are resolved by the conversion helper rather than rejected.
- **English-only UI**: labels and validation messages are not localized.

## Roadmap

- Category ordering and persistent collapsed state.
- Project-owner role and richer project ACL management.
- A "Shared with me" project view for direct project members.
- MFA recovery codes and an SSO provider configuration UI.
- Multi-resource scheduling with capacities, shifts, and partial working hours.
- Maintained statutory holiday datasets for more years/regions.
- Admin holiday-data import, remote manifest sync, and automated annual update
  prompts (deferred to the user-system phase).
- Shared people directory across projects with skill matrices.
- Deadline-aware/optimizing scheduling and automatic schedule repair.
- Cross-device durable undo and configurable checkpoint retention.
- Daily/reminder views: participant-friendly upcoming work and admin schedule
  summaries.
- AI-assisted task extraction with a human review/edit step before applying.
- Touch-friendly drag-and-drop, responsive layout, and localization.
- Shared session/rate-limit state for multi-worker API deployment.

## License

This project is licensed under the MIT License.
