import pytest

from app import create_app
from config import normalize_database_url


def test_normalize_database_url_accepts_render_postgres_scheme():
    assert (
        normalize_database_url("postgres://user:secret@host/database")
        == "postgresql://user:secret@host/database"
    )


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://user:secret@host/database",
        "sqlite:///next_episode.db",
        "",
        None,
    ],
)
def test_normalize_database_url_leaves_other_values_unchanged(url):
    assert normalize_database_url(url) == url


def test_production_rejects_sqlite_database_url():
    class ProductionSqliteConfig:
        TESTING = False
        ENVIRONMENT = "production"
        SECRET_KEY = "test-secret"
        SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
        SQLALCHEMY_TRACK_MODIFICATIONS = False

    with pytest.raises(
        RuntimeError,
        match="Production requires a PostgreSQL DATABASE_URL; SQLite is not allowed",
    ):
        create_app(ProductionSqliteConfig)
