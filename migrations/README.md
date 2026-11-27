# Database migrations

The initial migration creates the `adventures` table. The application also calls
`SQLAlchemy.create_all()` on startup for local development.

Apply `migrations/versions/001_create_adventures.py` SQL with a SQLite migration
tool or run `flask db` after configuring Flask-Migrate for a deployment.
