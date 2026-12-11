# Database migrations

Revisions `001` through `004` define the production schema as an ordered
Alembic chain. Revision `004` is the current head.

The app keeps `SQLAlchemy.create_all()` for SQLite local development and tests.
PostgreSQL startup deliberately does not create or alter schema; production
changes must go through migrations.

## Render / PostgreSQL

Set a PostgreSQL `DATABASE_URL` and run the migration as a **pre-deploy/release
command before the new web process starts**:

```text
flask --app wsgi:app db upgrade
```

Render may provide a URL beginning with `postgres://`; the application
normalizes that prefix to `postgresql://`. Production startup fails with a
clear error if the configured URL still points to SQLite.

Useful checks:

```text
flask --app wsgi:app db current
flask --app wsgi:app db heads
flask --app wsgi:app db upgrade
```

Downgrades are available for rollback planning, but take a database backup
before any production migration and test the rollback procedure in staging.
