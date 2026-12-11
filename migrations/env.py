import logging
from logging.config import fileConfig

from alembic import context
from flask import current_app

from app.extensions import db
import app.models.adventure  # noqa: F401


config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

logger = logging.getLogger("alembic.env")


def get_engine():
    return db.engine


def get_engine_url():
    url = str(get_engine().url).replace("%", "%%")
    return url


target_metadata = db.metadata
config.set_main_option("sqlalchemy.url", get_engine_url())


def run_migrations_offline():
    context.configure(
        url=get_engine_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with get_engine().connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            render_as_batch=get_engine().dialect.name == "sqlite",
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
