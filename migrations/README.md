# Database migrations

The application uses SQLAlchemy metadata and its built-in compatibility
migrations for SQLite. For PostgreSQL (or managed deployments), install the
PostgreSQL extra and use Alembic:

```bash
pip install -e ".[api,postgres]"
export DAG_DATABASE_URL="postgresql+psycopg://user:pass@host/db"
alembic revision --autogenerate -m "baseline"
alembic upgrade head
```

Generate one baseline revision for a fresh database, commit it, and use
`alembic upgrade head` on subsequent deployments. The application also calls
`Base.metadata.create_all()` at startup for local SQLite use.
