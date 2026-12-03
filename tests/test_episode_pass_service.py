import pytest

from app.extensions import db
from app.models.adventure import EpisodeUnlock
from app.services.episode_pass_service import (
    PASS_7_EPISODES,
    PASS_30_EPISODES,
    PASS_FULL_SEASON,
    can_unlock_episode,
    create_pass,
    unlock_episode,
)


PHONE = "+447700900123"


def episode(number, season=1, world="platform13"):
    return {"episode_id": f"{world}_ep{number}", "world": world, "season": season}


@pytest.mark.parametrize(
    ("product", "price", "remaining"),
    [(PASS_7_EPISODES, 299, 7), (PASS_30_EPISODES, 899, 30),
     (PASS_FULL_SEASON, 2099, None)],
)
def test_new_pass_products(app, product, price, remaining):
    with app.app_context():
        purchase = create_pass(PHONE, "platform13", 1, product, "cs_test")
        assert purchase.amount_pence == price
        assert purchase.remaining == remaining


def test_episode_unlock_charges_once_and_quota_crosses_seasons(app):
    with app.app_context():
        purchase = create_pass(PHONE, "platform13", 1, PASS_7_EPISODES, "cs_test")
        assert can_unlock_episode(PHONE, episode(2))
        assert purchase.remaining == 7
        assert unlock_episode(PHONE, episode(2))
        assert unlock_episode(PHONE, episode(2))
        assert unlock_episode(PHONE, episode(8, season=2))
        db.session.refresh(purchase)
        assert purchase.remaining == 5
        assert EpisodeUnlock.query.count() == 2
        for number in range(9, 14):
            assert unlock_episode(PHONE, episode(number, season=2))
        assert not can_unlock_episode(PHONE, episode(14, season=2))
        assert not unlock_episode(PHONE, episode(14, season=2))
        assert can_unlock_episode(PHONE, episode(2))
        assert unlock_episode(PHONE, episode(2))


def test_full_season_is_limited_to_its_world_and_season(app):
    with app.app_context():
        purchase = create_pass(
            PHONE, "platform13", 1, PASS_FULL_SEASON, "cs_full"
        )
        assert can_unlock_episode(PHONE, episode(2))
        assert unlock_episode(PHONE, episode(2))
        assert unlock_episode(PHONE, episode(3))
        db.session.refresh(purchase)
        assert purchase.remaining is None
        assert not can_unlock_episode(PHONE, episode(8, season=2))
        assert not unlock_episode(PHONE, episode(8, season=2))
        assert not unlock_episode(PHONE, episode(2, world="other"))


def test_episode_one_is_free_and_does_not_consume_a_pass(app):
    with app.app_context():
        purchase = create_pass(
            PHONE, "platform13", 1, PASS_7_EPISODES, "cs_free"
        )

        assert can_unlock_episode(PHONE, episode(1))
        assert unlock_episode(PHONE, episode(1))
        db.session.refresh(purchase)
        assert purchase.remaining == 7
        assert EpisodeUnlock.query.count() == 0


def test_new_purchase_replaces_previous_pass_and_webhook_retry_is_idempotent(app):
    with app.app_context():
        first = create_pass(PHONE, "platform13", 1, PASS_30_EPISODES, "cs_first")
        second = create_pass(PHONE, "platform13", 1, PASS_7_EPISODES, "cs_second")
        assert first.replaced_at is not None
        assert create_pass(PHONE, "platform13", 1, PASS_30_EPISODES, "cs_first") == first
        assert second.replaced_at is None
        assert unlock_episode(PHONE, episode(2))
        db.session.refresh(second)
        assert second.remaining == 6
        with pytest.raises(ValueError, match="does not match"):
            create_pass(PHONE, "platform13", 1, PASS_7_EPISODES, "cs_first")


def test_unlock_is_rolled_back_with_failed_delivery(app):
    with app.app_context():
        purchase = create_pass(PHONE, "platform13", 1, PASS_7_EPISODES, "cs_test")
        db.session.commit()
        assert unlock_episode(PHONE, episode(2))
        db.session.rollback()
        db.session.refresh(purchase)
        assert purchase.remaining == 7
        assert EpisodeUnlock.query.count() == 0


def test_episode_pass_migration_round_trip(monkeypatch):
    from importlib import import_module

    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import create_engine, inspect

    migration = import_module("migrations.versions.005_episode_passes")
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        operations = Operations(MigrationContext.configure(connection))
        monkeypatch.setattr(migration, "op", operations)
        migration.upgrade()
        inspector = inspect(connection)
        assert inspector.has_table("episode_passes")
        assert inspector.has_table("episode_unlocks")
        assert any(
            index["name"] == "uq_active_episode_pass"
            for index in inspector.get_indexes("episode_passes")
        )
        migration.upgrade()
        migration.downgrade()
        assert not inspect(connection).has_table("episode_passes")
        assert not inspect(connection).has_table("episode_unlocks")
    engine.dispose()


def test_complimentary_unlock_migration_preserves_rows_and_blocks_unsafe_downgrade(
    app, monkeypatch
):
    from importlib import import_module

    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration = import_module("migrations.versions.007_complimentary_episode_unlocks")
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(sa.text(
            "CREATE TABLE episode_passes (id INTEGER PRIMARY KEY)"
        ))
        connection.execute(sa.text(
            "CREATE TABLE episode_unlocks ("
            "id INTEGER PRIMARY KEY, phone_number VARCHAR(32) NOT NULL, "
            "episode_id VARCHAR(64) NOT NULL, episode_pass_id INTEGER NOT NULL "
            "REFERENCES episode_passes(id), unlocked_at DATETIME NOT NULL, "
            "CONSTRAINT uq_phone_episode_unlock UNIQUE (phone_number, episode_id))"
        ))
        connection.execute(sa.text("INSERT INTO episode_passes (id) VALUES (1)"))
        connection.execute(sa.text(
            "INSERT INTO episode_unlocks VALUES (1, '+15550000000', 'ep2', 1, '2026-01-01')"
        ))
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
        assert connection.execute(sa.text(
            "SELECT episode_pass_id FROM episode_unlocks WHERE id = 1"
        )).scalar() == 1
        connection.execute(sa.text(
            "INSERT INTO episode_unlocks VALUES (2, '+15550000000', 'ep3', NULL, '2026-01-01')"
        ))
        with pytest.raises(RuntimeError, match="complimentary"):
            migration.downgrade()
        connection.execute(sa.text("DELETE FROM episode_unlocks WHERE id = 2"))
        migration.downgrade()
        assert not next(
            column["nullable"] for column in sa.inspect(connection).get_columns("episode_unlocks")
            if column["name"] == "episode_pass_id"
        )
    engine.dispose()

    with app.app_context(), db.engine.begin() as connection:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
