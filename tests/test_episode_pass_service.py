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


def test_complimentary_pass_grant_is_retry_safe_and_enables_next(app, client, monkeypatch):
    from app.models.adventure import Adventure, AdventureStatus, EpisodePass
    from scripts.grant_seven_episode_pass import grant_pass

    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, body: sent.append(body),
    )
    with app.app_context():
        adventure = Adventure(
            phone_number=PHONE,
            episode_id="platform13_split_ep1",
            status=AdventureStatus.PAYWALL,
            sms_consent=True,
        )
        db.session.add(adventure)
        db.session.commit()
        purchase, created = grant_pass(adventure.id, "test-grant")
        assert created
        assert purchase.amount_pence == 0
        assert purchase.remaining == 7
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.next_episode_available_at is not None
        assert grant_pass(adventure.id, "test-grant")[1] is False
        assert EpisodePass.query.count() == 1
        assert sent == []
        purchase_id = purchase.id

    response = client.post("/sms", data={"From": PHONE, "Body": "NEXT"})
    assert response.get_json()["status"] == "STARTED"
    with app.app_context():
        assert db.session.get(EpisodePass, purchase_id).remaining == 6


def test_complimentary_pass_refuses_to_replace_usable_pass(app):
    from app.models.adventure import Adventure, AdventureStatus
    from scripts.grant_seven_episode_pass import grant_pass

    with app.app_context():
        adventure = Adventure(
            phone_number=PHONE,
            episode_id="platform13_split_ep1",
            status=AdventureStatus.ACTIVE,
            sms_consent=True,
        )
        db.session.add(adventure)
        existing = create_pass(PHONE, "platform13", 1, PASS_30_EPISODES, "cs_paid")
        db.session.commit()
        with pytest.raises(ValueError, match="already has a usable pass"):
            grant_pass(adventure.id, "test-grant")
        assert existing.replaced_at is None
        assert existing.remaining == 30


def test_complimentary_pass_requires_consent_and_can_replace_exhausted_pass(app):
    from app.models.adventure import Adventure, AdventureStatus
    from scripts.grant_seven_episode_pass import grant_pass

    with app.app_context():
        adventure = Adventure(
            phone_number=PHONE,
            episode_id="platform13_split_ep1",
            status=AdventureStatus.OPTED_OUT,
            sms_consent=False,
        )
        db.session.add(adventure)
        old_pass = create_pass(PHONE, "platform13", 1, PASS_7_EPISODES, "cs_old")
        old_pass.remaining = 0
        db.session.commit()
        with pytest.raises(ValueError, match="opted out"):
            grant_pass(adventure.id, "test-grant")
        assert old_pass.replaced_at is None
        adventure.status = AdventureStatus.ACTIVE
        with pytest.raises(ValueError, match="consent"):
            grant_pass(adventure.id, "test-grant")
        adventure.sms_consent = True
        new_pass, created = grant_pass(adventure.id, "test-grant")
        assert created
        assert new_pass.remaining == 7
        assert old_pass.replaced_at is not None


def test_complimentary_pass_script_persists_to_configured_database(tmp_path):
    import os
    import subprocess
    import sys

    from flask import Flask
    from app.models.adventure import Adventure, AdventureStatus, EpisodePass

    database = tmp_path / "grant.db"
    application = Flask(__name__)
    application.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{database.as_posix()}"
    db.init_app(application)
    with application.app_context():
        db.create_all()
        adventure = Adventure(
            phone_number=PHONE,
            episode_id="platform13_split_ep1",
            status=AdventureStatus.PAYWALL,
            sms_consent=True,
        )
        db.session.add(adventure)
        db.session.commit()
        adventure_id = adventure.id

    env = os.environ.copy()
    env["DATABASE_URL"] = application.config["SQLALCHEMY_DATABASE_URI"]
    result = subprocess.run(
        [
            sys.executable, "-m", "scripts.grant_seven_episode_pass",
            "--adventure-id", str(adventure_id), "--grant-id", "cli-test",
        ],
        env=env, capture_output=True, text=True, check=True,
    )
    assert "7 episodes remaining" in result.stdout
    with application.app_context():
        purchase = EpisodePass.query.one()
        assert purchase.remaining == 7
        assert purchase.amount_pence == 0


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
