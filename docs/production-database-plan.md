# Production Database Persistence Plan

## Goal

Replace ephemeral production SQLite storage with PostgreSQL on Render while
keeping the migration reversible, observable, and affordable.

## Current risk

- `DATABASE_URL` defaults to local SQLite.
- Render web-service filesystems are not durable unless persistent storage is
  explicitly configured.
- `db.create_all()` creates missing tables but is not a safe production upgrade
  mechanism.
- The migration files contain deployment SQL but are not currently applied by a
  migration runner.

## Recommended low-cost architecture

Use Render PostgreSQL plus the existing Flask web service:

```text
Users -> Render Web Service -> PostgreSQL
                            -> daily logical backup to inexpensive object storage
```

This avoids a paid Render persistent disk, supports multiple web instances, and
keeps transactions and scheduler state in one durable database.

Use the smallest PostgreSQL plan that supports the expected test traffic. Do
not scale to larger compute or storage until monitoring or capacity data
requires it.

## Phase 1: Make deployments safe

1. Add Alembic/Flask-Migrate to the project.
2. Convert the existing migration SQL into ordered Alembic revisions.
3. Run migrations from a release/pre-deploy command:

   ```text
   flask --app wsgi:app db upgrade
   ```

   Run this command before the new Render web process starts.
4. Stop running schema mutations from `create_app()` in production.
5. Keep SQLite only for local development and unit tests.
6. Make production startup fail clearly when `DATABASE_URL` is missing or still
   points to SQLite.

## Phase 2: Provision PostgreSQL

1. Create a Render PostgreSQL instance in the same region as the web service.
2. Copy its internal connection URL into the web service's private
   `DATABASE_URL`.
3. Ensure the URL uses SSL for any external/non-private access.
4. Keep the database inaccessible from the public internet unless operationally
   required.
5. Set a connection limit below the database plan's maximum and tune SQLAlchemy
   pooling conservatively.

## Phase 3: Validate an empty migration

Before migrating customer data:

1. Point a staging service at a fresh empty PostgreSQL database.
2. Run all Alembic migrations.
3. Run the full automated test suite against SQLite and a focused PostgreSQL
   integration suite.
4. Verify these critical workflows:
   - start adventure
   - answer and reminder scheduling
   - STOP/HELP
   - Quota-based daily episode release and renewal offer
   - `NEXT` immediate episode delivery and quota decrement
   - Full Season Pass unlimited access
   - Stripe webhook idempotency
   - admin update/delete
5. Confirm row counts and key indexes.

## Phase 4: Migrate existing production data

1. Put a short maintenance window in place.
2. Stop or pause the scheduler and Twilio intake.
3. Export SQLite with a consistent read-only backup:

   ```text
   sqlite3 next_episode.db ".backup 'next_episode-pre-postgres.sqlite3'"
   ```

4. Store a checksum and timestamp for that backup.
5. Copy the backup off the Render instance before changing production.
6. Convert/import tables into PostgreSQL in foreign-key order:
   1. `adventures`
   2. `question_usage`
   3. `sms_deliveries`
   4. `season_purchases`
   5. `episode_completions`
7. Validate:
   - per-table row counts
   - unique phone/world/season purchases
   - no orphaned child rows
   - latest status and release timestamps
   - consent and opt-out flags
8. Do not delete the SQLite backup until at least one full release cycle has
   succeeded.

If production currently has no valuable user rows, skip the data conversion
and perform a clean migration; retain a zero-row snapshot for evidence.

## Phase 5: Controlled cutover

1. Keep the old web service code deployed while migrations run.
2. Set the new PostgreSQL `DATABASE_URL`.
3. Deploy the database-enabled build once.
4. Verify `/health` plus a database read through the admin API.
5. Keep the service read-only or paused for the first smoke test.
6. Resume Twilio/Stripe webhooks only after:
   - a test adventure can be created
   - an answer advances correctly
   - a scheduler due row can be read
   - webhook idempotency is confirmed
7. Monitor database connections, HTTP 5xx responses, and failed scheduled jobs.

## Rollback

Rollback the application without rolling back or deleting PostgreSQL data.

1. Pause inbound webhooks and scheduler jobs.
2. Re-deploy the previous application revision.
3. Restore the matching `DATABASE_URL`.
4. If the cutover writes are minimal and the database schema is backward
   compatible, continue on PostgreSQL.
5. If SQLite must be reused, restore the timestamped SQLite backup rather than
   copying backward from an unverified PostgreSQL state.
6. Communicate that any messages received during rollback are paused for manual
   reconciliation.

Never use a destructive database downgrade during the first production cutover.

## Backups

Minimum policy:

- daily PostgreSQL logical backup
- retain 7 daily backups initially
- retain one weekly backup
- encrypt backups and restrict access
- test restore monthly or before a major release
- retain the pre-cutover SQLite backup separately

Use the provider's built-in backups if included in the selected plan. Otherwise,
run `pg_dump` from a scheduled low-cost job and upload only the encrypted dump
to object storage. Do not store backups in the Git repository.

## Cost controls

- Start with the smallest managed PostgreSQL tier that meets expected traffic.
- Avoid extra web workers until concurrency measurements require them.
- Use one scheduler process initially; if workers increase, add a leader-lock or
  distributed job store to prevent duplicate releases.
- Add database alerts before upgrading compute:
  - connection usage
  - storage percentage
  - failed queries
  - deadlocks/timeouts
  - backup age
- Review backup storage and retention monthly.
- Keep PostgreSQL, web, and any backup job in the same region to avoid transfer
  and latency cost.

## Required engineering changes

1. Normalize Render URLs:
   - Render may provide `postgres://`; SQLAlchemy expects `postgresql://`.
2. Add a database health check that performs a trivial `SELECT 1` without
   exposing database details.
3. Add PostgreSQL to CI as a focused integration job.
4. Add an idempotent migration command and deployment check.
5. Add request/job metrics for failed transactions and retry counts.
6. Document and test restore commands.

## Definition of done

- Production no longer uses SQLite.
- A redeploy leaves all player progress unchanged.
- Backups are automatic and a restore has been demonstrated.
- Migrations run before the app serves traffic.
- Finite episode-pass quota and scheduled-release state remain correct across restart.
- Duplicate Stripe webhooks remain idempotent after restart.
- STOP/opt-out state survives redeployment.
- Rollback does not require data deletion.

## Recommended execution order

1. Low risk: add Alembic and PostgreSQL CI.
2. Low cost: provision the smallest Render PostgreSQL plan in staging.
3. Validate migrations and test restore.
4. Migrate production during a short maintenance window.
5. Observe for one week.
6. Only then resize or add higher-availability features.
