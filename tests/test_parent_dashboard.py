import hashlib
import re
from datetime import datetime, timedelta, timezone
from importlib import import_module

import pytest

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, SmsMessageLog
from app.services.adventure_service import AdventureService
from app.services.episode_pass_service import PASS_7_EPISODES, create_pass


@pytest.fixture
def signup(client, app, monkeypatch):
    sent = []
    app.config["PUBLIC_BASE_URL"] = "https://next.example"
    app.config["TWILIO_SMS_TEST_MODE"] = False
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, message: sent.append((phone, message)),
    )

    def create(delivery_target="child"):
        data = {
            "phone_number": "+447700900111",
            "parent_phone_number": "+447700900222",
            "delivery_target": delivery_target,
            "sms_consent": True,
            "name": "Alex",
        }
        response = client.post("/api/adventures/start", json=data)
        assert response.status_code == 201
        assert response.get_json()["dashboard_link_status"] == "sent"
        token = re.search(r"/parent/([A-Za-z0-9_-]{32})", sent[-1][1]).group(1)
        return response.get_json()["id"], token, sent

    return create


def csrf_for(client, token):
    response = client.get(f"/parent/{token}")
    assert response.status_code == 200
    return re.search(
        r'name="csrf_token" value="([^"]+)"', response.get_data(as_text=True)
    ).group(1)


def test_signup_sends_private_link_to_parent_and_hashes_token(signup, client, app):
    adventure_id, token, sent = signup()
    assert [phone for phone, _ in sent] == ["+447700900111", "+447700900222"]
    assert "/parent/" not in sent[0][1]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.dashboard_token_hash == hashlib.sha256(token.encode()).hexdigest()
        assert token not in str(adventure.to_dict())
        assert "body" not in SmsMessageLog.__table__.columns
    response = client.get(f"/parent/{token}")
    assert b"Parent Dashboard" in response.data
    assert b"Recent SMS activity" in response.data
    assert b"message text is not stored" in response.data
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"
    assert client.get("/parent/invalid").status_code == 404


def test_parent_phone_delivery_uses_story_phone(signup):
    _, _, sent = signup("parent")
    assert [phone for phone, _ in sent] == ["+447700900111", "+447700900111"]


def test_web_signup_sends_link_to_parent_phone(client, app, monkeypatch):
    sent = []
    app.config.update(PUBLIC_BASE_URL="https://next.example", TWILIO_SMS_TEST_MODE=False)
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, message: sent.append((phone, message)),
    )
    response = client.post("/start", data={
        "name": "Alex",
        "phone_number": "+447700900111",
        "parent_phone_number": "+447700900222",
        "delivery_target": "child",
        "sms_consent": "yes",
    })
    assert response.status_code == 302
    assert [phone for phone, _ in sent] == ["+447700900111", "+447700900222"]
    assert "/parent/" in sent[1][1]


def test_activity_feed_shows_metadata_without_content(signup, client, app):
    adventure_id, token, _ = signup()
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        db.session.add(SmsMessageLog(
            direction="inbound", phone_number=adventure.phone_number,
            status="received", body_length=5,
        ))
        db.session.commit()
    response = client.get(f"/parent/{token}")
    assert b"Received" in response.data
    assert b"received" in response.data
    assert b"5 characters" in response.data


def test_dashboard_offers_payment_for_locked_next_episode(signup, client):
    _, token, _ = signup()
    response = client.get(f"/parent/{token}")
    assert b"Choose a pass and pay" in response.data
    assert b"7 Episode Pass" in response.data
    assert b"30 Episode Pass" in response.data
    assert b"Full Season Pass" in response.data
    assert b"&pound;2.99" in response.data
    assert b"&pound;8.99" in response.data
    assert b"&pound;20.99" in response.data
    purchase_path = re.search(
        r'href="([^"]+)"[^>]*>Choose a pass and pay',
        response.get_data(as_text=True),
    ).group(1)
    purchase = client.get(purchase_path)
    assert purchase.status_code == 200
    assert b"Choose 7 Episode Pass" in purchase.data
    assert b"Choose 30 Episode Pass" in purchase.data
    assert b"Choose Full Season Pass" in purchase.data


@pytest.mark.parametrize(
    ("product", "amount"),
    [("PASS_7_EPISODES", 299), ("PASS_30_EPISODES", 899), ("PASS_FULL_SEASON", 2099)],
)
def test_dashboard_purchase_reaches_stripe_checkout(
    signup, client, app, monkeypatch, product, amount
):
    from types import SimpleNamespace

    calls = []

    def create_session(params, options):
        calls.append(params)
        return SimpleNamespace(id="cs_dashboard", url="https://checkout.stripe.test/session")

    app.config["STRIPE_SECRET_KEY"] = "sk_test_value"
    monkeypatch.setattr(
        "app.services.payment_service.stripe.StripeClient",
        lambda key: SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(
            sessions=SimpleNamespace(create=create_session)
        ))),
    )
    _, token, _ = signup()
    dashboard = client.get(f"/parent/{token}").get_data(as_text=True)
    purchase_path = re.search(
        r'href="([^"]+)"[^>]*>Choose a pass and pay', dashboard
    ).group(1)

    response = client.post(f"{purchase_path}/{product}")
    assert response.status_code == 302
    assert response.location == "https://checkout.stripe.test/session"
    assert calls[0]["metadata"]["product"] == product
    assert calls[0]["line_items"][0]["price_data"]["unit_amount"] == amount


@pytest.mark.parametrize(
    "entitlement", ["active_pass", "already_unlocked", "exhausted_but_unlocked"]
)
def test_dashboard_hides_payment_when_next_episode_is_available(
    signup, client, app, entitlement
):
    from app.models.adventure import EpisodeUnlock

    adventure_id, token, _ = signup()
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        if entitlement == "active_pass":
            create_pass(adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_dashboard")
        if entitlement == "exhausted_but_unlocked":
            purchase = create_pass(
                adventure.phone_number, "platform13", 1, PASS_7_EPISODES,
                "cs_exhausted_unlocked",
            )
            purchase.remaining = 0
        if entitlement != "active_pass":
            db.session.add(EpisodeUnlock(
                phone_number=adventure.phone_number,
                episode_id="platform13_split_ep2",
            ))
        db.session.commit()
    response = client.get(f"/parent/{token}")
    assert b"Choose a pass and pay" not in response.data
    assert b"Choose an episode pass" not in response.data


@pytest.mark.parametrize("status", [AdventureStatus.OPTED_OUT, AdventureStatus.RELEASING_EPISODE])
def test_dashboard_hides_payment_when_story_cannot_advance(signup, client, app, status):
    adventure_id, token, _ = signup()
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = status
        db.session.commit()
    assert b"Choose a pass and pay" not in client.get(f"/parent/{token}").data


def test_dashboard_offers_payment_after_pass_is_exhausted(signup, client, app):
    adventure_id, token, _ = signup()
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        purchase = create_pass(
            adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_exhausted"
        )
        purchase.remaining = 0
        adventure.status = AdventureStatus.PAYWALL
        db.session.commit()
    assert b"Choose a pass and pay" in client.get(f"/parent/{token}").data


def test_dashboard_hides_payment_when_no_next_episode(signup, client, app):
    adventure_id, token, _ = signup()
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.episode_id = "platform13_split_ep60"
        adventure.status = AdventureStatus.COMPLETED
        adventure.current_question_id = None
        db.session.commit()
    response = client.get(f"/parent/{token}")
    assert b"Choose a pass and pay" not in response.data
    assert b"Choose an episode pass" not in response.data


def test_dashboard_offers_next_season_when_full_pass_does_not_cover_it(
    signup, client, app, monkeypatch
):
    from app.services.episode_pass_service import PASS_FULL_SEASON
    from app.services.story_service import StoryService

    adventure_id, token, _ = signup()
    original_load = StoryService.load_episode
    original_next = StoryService.get_next_episode

    def load_with_next_season(self, episode_id):
        episode = original_load(self, episode_id)
        if episode_id == "platform13_split_ep30":
            episode["next_episode_id"] = "platform13_split_ep31"
        return episode

    def next_season(self, episode_id):
        if episode_id == "platform13_split_ep30":
            return self.load_episode("platform13_split_ep31")
        return original_next(self, episode_id)

    monkeypatch.setattr(StoryService, "load_episode", load_with_next_season)
    monkeypatch.setattr(StoryService, "get_next_episode", next_season)
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.episode_id = "platform13_split_ep30"
        adventure.status = AdventureStatus.ACTIVE
        adventure.current_question_id = None
        create_pass(adventure.phone_number, "platform13", 1, PASS_FULL_SEASON, "cs_season1")
        db.session.commit()
    assert b"Choose a pass and pay" not in client.get(f"/parent/{token}").data
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.WAITING_EPISODE
        db.session.commit()
    response = client.get(f"/parent/{token}")
    purchase_path = re.search(
        r'href="([^"]+)"[^>]*>Choose a pass and pay',
        response.get_data(as_text=True),
    ).group(1)
    assert b"Season 2" in client.get(purchase_path).data


@pytest.mark.parametrize("parent_phone", [None, "+447700900111", "invalid"])
def test_child_signup_requires_separate_parent_phone(client, parent_phone):
    response = client.post("/api/adventures/start", json={
        "phone_number": "+447700900111", "parent_phone_number": parent_phone,
        "delivery_target": "child", "sms_consent": True,
    })
    assert response.status_code == 400


def test_existing_adventure_cannot_be_reassigned_to_new_parent(signup, client, app):
    adventure_id, token, sent = signup()
    sent.clear()
    response = client.post("/api/adventures/start", json={
        "phone_number": "+447700900111", "parent_phone_number": "+447700900333",
        "delivery_target": "child", "sms_consent": True,
    })
    assert response.get_json()["dashboard_link_status"] == "not_sent_existing_adventure"
    assert sent == []
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.parent_phone_number == "+447700900222"
        assert adventure.dashboard_token_hash == hashlib.sha256(token.encode()).hexdigest()


def test_dashboard_requires_csrf_for_controls(signup, client):
    _, token, _ = signup()
    assert client.post(f"/parent/{token}/toggle-pause").status_code == 400
    csrf = csrf_for(client, token)
    assert client.post(f"/parent/{token}/schedule", data={
        "csrf_token": csrf, "delivery_time": "21:59"
    }).status_code == 400
    assert client.post(f"/parent/{'x' * 32}/send-now", data={
        "csrf_token": csrf
    }).status_code == 404


def test_pausing_allows_answer_and_blocks_scheduled_release(signup, client, app):
    from app.scheduler.jobs import release_due_episodes

    adventure_id, token, sent = signup()
    csrf = csrf_for(client, token)
    assert client.post(f"/parent/{token}/toggle-pause", data={"csrf_token": csrf}).status_code == 302
    sent.clear()
    response = client.post("/sms", data={"From": "+447700900111", "Body": "B"})
    assert response.get_json()["answer_result"] == "correct"
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.is_paused
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        adventure.next_episode_available_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(minutes=1)
        db.session.commit()
        sent.clear()
        release_due_episodes(app)
        db.session.refresh(adventure)
        assert adventure.episode_id == "platform13_split_ep1"
        assert sent == []
    assert client.post(f"/parent/{token}/schedule", data={
        "csrf_token": csrf, "delivery_time": "19:30"
    }).status_code == 302
    assert client.post(f"/parent/{token}/toggle-pause", data={"csrf_token": csrf}).status_code == 302
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert not adventure.is_paused
        assert adventure.delivery_time == "19:30"
        assert adventure.next_episode_available_at > AdventureService._utc_now()


def test_send_now_uses_pass_and_prevents_scheduled_duplicate(signup, client, app):
    from app.scheduler.jobs import release_due_episodes

    adventure_id, token, sent = signup()
    csrf = csrf_for(client, token)
    client.post("/sms", data={"From": "+447700900111", "Body": "B"})
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        purchase = create_pass(adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_parent")
        adventure.next_episode_available_at = AdventureService._utc_now() - timedelta(minutes=1)
        db.session.commit()
        purchase_id = purchase.id
    sent.clear()
    response = client.post(f"/parent/{token}/send-now", data={"csrf_token": csrf})
    assert response.status_code == 302
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.episode_id == "platform13_split_ep2"
        assert adventure.status == AdventureStatus.ACTIVE
        assert adventure.next_episode_available_at is None
        assert db.session.get(type(purchase), purchase_id).remaining == 6
        assert len(sent) == 1
        release_due_episodes(app)
        assert len(sent) == 1


def test_send_now_without_pass_does_not_send(signup, client, app):
    adventure_id, token, sent = signup()
    csrf = csrf_for(client, token)
    client.post("/sms", data={"From": "+447700900111", "Body": "B"})
    sent.clear()
    response = client.post(
        f"/parent/{token}/send-now", data={"csrf_token": csrf}, follow_redirects=True
    )
    assert b"episode pass is required" in response.data
    assert sent == []
    with app.app_context():
        assert db.session.get(Adventure, adventure_id).status == AdventureStatus.PAYWALL


def test_send_now_does_not_duplicate_a_claimed_release(signup, client, app):
    adventure_id, token, sent = signup()
    csrf = csrf_for(client, token)
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.RELEASING_EPISODE
        db.session.commit()
    sent.clear()
    client.post(f"/parent/{token}/send-now", data={"csrf_token": csrf})
    assert sent == []
    with app.app_context():
        assert db.session.get(Adventure, adventure_id).status == AdventureStatus.RELEASING_EPISODE


def test_send_now_respects_opt_out(signup, client):
    _, token, sent = signup()
    csrf = csrf_for(client, token)
    client.post("/sms", data={"From": "+447700900111", "Body": "STOP"})
    sent.clear()
    response = client.post(
        f"/parent/{token}/send-now", data={"csrf_token": csrf}, follow_redirects=True
    )
    assert response.status_code == 404
    assert sent == []


def test_send_failure_restores_waiting_state_and_quota(signup, client, app, monkeypatch):
    adventure_id, token, _ = signup()
    csrf = csrf_for(client, token)
    client.post("/sms", data={"From": "+447700900111", "Body": "B"})
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        purchase = create_pass(adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_parent_failure")
        db.session.commit()
        purchase_id = purchase.id
        due_at = adventure.next_episode_available_at
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, message: (_ for _ in ()).throw(RuntimeError("send failed")),
    )
    with pytest.raises(RuntimeError, match="send failed"):
        client.post(f"/parent/{token}/send-now", data={"csrf_token": csrf})
    with app.app_context():
        from app.models.adventure import EpisodePass, EpisodeUnlock

        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.episode_id == "platform13_split_ep1"
        assert adventure.next_episode_available_at == due_at
        assert db.session.get(EpisodePass, purchase_id).remaining == 7
        assert EpisodeUnlock.query.filter_by(episode_id="platform13_split_ep2").count() == 0


def test_pause_wins_race_against_scheduler_claim(signup, app, monkeypatch):
    from app.scheduler.jobs import release_due_episodes

    adventure_id, _, sent = signup()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.next_episode_available_at = now - timedelta(minutes=1)
        db.session.commit()
        sent.clear()

        def pause_before_claim(service, due_adventure):
            due_adventure.is_paused = True
            db.session.commit()
            return True

        monkeypatch.setattr(AdventureService, "can_unlock_next_episode", pause_before_claim)
        monkeypatch.setattr(AdventureService, "next_allowed_message_time", lambda self, adventure, at: at)
        release_due_episodes(app)
        db.session.refresh(adventure)
        assert adventure.is_paused
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert sent == []


def test_paused_purchase_waits_for_resume(signup, app):
    adventure_id, _, sent = signup()
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        adventure.is_paused = True
        adventure.episode_available_at = AdventureService._utc_now() - timedelta(days=3)
        create_pass(adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_paused")
        db.session.commit()
        sent.clear()
        assert AdventureService().activate_purchase(adventure) == "waiting"
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert sent == []


def test_paused_story_does_not_send_reminder(signup, app):
    from app.scheduler.jobs import send_reminders

    adventure_id, _, sent = signup()
    app.config["REMINDERS_ENABLED"] = True
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.is_paused = True
        adventure.next_available_at = AdventureService._utc_now() - timedelta(minutes=1)
        db.session.commit()
        sent.clear()
        send_reminders(app)
        assert sent == []


def test_dashboard_link_failure_is_reported_without_leaking_token(client, app, monkeypatch):
    sent = []
    app.config["PUBLIC_BASE_URL"] = "https://next.example"
    app.config["TWILIO_SMS_TEST_MODE"] = False

    def send(self, phone, message):
        if sent:
            raise RuntimeError("link send failed")
        sent.append(message)

    monkeypatch.setattr("app.services.sms_service.SmsService.send_sms", send)
    response = client.post("/api/adventures/start", json={
        "phone_number": "+447700900111", "sms_consent": True,
    })
    assert response.status_code == 201
    assert response.get_json()["dashboard_link_status"] == "failed"
    with app.app_context():
        adventure = db.session.get(Adventure, response.get_json()["id"])
        assert adventure.dashboard_token_hash is None


def test_stop_from_parent_phone_opts_out_and_revokes_dashboard_link(app):
    from app.webhooks.twilio import handle_keyword

    with app.app_context():
        adventure = Adventure(
            phone_number="+447700900111", parent_phone_number="+447700900222",
            delivery_target="child", sms_consent=True,
            status=AdventureStatus.COMPLETED, dashboard_token_hash="x" * 64,
            episode_id="platform13_ep1", current_scene_id="P13-E1-S1",
        )
        db.session.add(adventure)
        db.session.commit()

        assert "unsubscribed" in handle_keyword("+447700900222", "stop")

        db.session.refresh(adventure)
        assert adventure.status == AdventureStatus.OPTED_OUT
        assert adventure.sms_consent is False
        assert adventure.dashboard_token_hash is None


def test_renewal_offer_goes_only_to_verified_parent_number(app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, body: sent.append((phone, body)),
    )
    with app.app_context():
        child = Adventure(
            phone_number="+447700900111", parent_phone_number="+447700900222",
            delivery_target="child", episode_id="platform13_ep1",
            current_scene_id="P13-E1-S1",
        )
        legacy_child = Adventure(
            phone_number="+447700900333", delivery_target="child",
            episode_id="platform13_ep1", current_scene_id="P13-E1-S1",
        )
        parent = Adventure(
            phone_number="+447700900444", delivery_target="parent",
            episode_id="platform13_ep1", current_scene_id="P13-E1-S1",
        )
        service = AdventureService()
        for adventure in (child, legacy_child, parent):
            service.send_renewal_offer(adventure)

    assert [phone for phone, _ in sent] == ["+447700900222", "+447700900444"]


def test_production_dashboard_rejects_weak_session_secret(signup, client, monkeypatch):
    _, token, _ = signup()
    monkeypatch.setattr("app._is_production", lambda app: True)
    assert client.get(f"/parent/{token}").status_code == 503


def test_admin_reissues_link_only_after_parent_verification(signup, client, app):
    adventure_id, old_token, sent = signup()
    app.config["ADMIN_API_KEY"] = "test-admin"
    url = f"/api/admin/adventures/{adventure_id}/parent-dashboard-link"
    data = {"parent_phone_number": "+447700900333", "parent_consent": True}
    assert client.post(url, json=data).status_code == 401
    assert client.post(url, headers={"X-Admin-Key": "test-admin"}, json={
        **data, "parent_consent": False,
    }).status_code == 400
    sent.clear()
    response = client.post(url, headers={"X-Admin-Key": "test-admin"}, json=data)
    assert response.get_json() == {"status": "sent"}
    assert sent[0][0] == "+447700900333"
    new_token = re.search(r"/parent/([A-Za-z0-9_-]{32})", sent[0][1]).group(1)
    assert client.get(f"/parent/{old_token}").status_code == 404
    assert client.get(f"/parent/{new_token}").status_code == 200


def test_dashboard_migration_handles_existing_sqlite_schema(monkeypatch, app):
    import sqlalchemy as sa
    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    migration = import_module("migrations.versions.008_parent_dashboard")
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(sa.text("CREATE TABLE adventures (id INTEGER PRIMARY KEY)"))
        connection.execute(sa.text("INSERT INTO adventures (id) VALUES (1)"))
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
        migration.upgrade()
        assert connection.execute(sa.text(
            "SELECT is_paused FROM adventures WHERE id = 1"
        )).scalar() == 0
        indexes = sa.inspect(connection).get_indexes("adventures")
        assert any(index["name"] == "ix_adventures_dashboard_token_hash" and index["unique"]
                   for index in indexes)
        migration.downgrade()
        assert {column["name"] for column in sa.inspect(connection).get_columns("adventures")} == {"id"}
    engine.dispose()
    with app.app_context(), db.engine.begin() as connection:
        monkeypatch.setattr(migration, "op", Operations(MigrationContext.configure(connection)))
        migration.upgrade()
