import pytest

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, EpisodeUnlock, QuestionUsage

PHONE = "+447700900555"
HEADERS = {"X-Admin-Key": "test-admin-key"}


@pytest.fixture
def started(client, app):
    app.config["ADMIN_API_KEY"] = "test-admin-key"
    sent = []

    def fake_send(self, to, body, allow_suppressed=False):
        sent.append((to, body))
        from types import SimpleNamespace

        return SimpleNamespace(sid="SM1", status="queued", error_code=None, error_message=None)

    from app.services.sms_service import SmsService

    original = SmsService.send_sms
    SmsService.send_sms = fake_send
    response = client.post(
        "/api/adventures/start", json={"phone_number": PHONE, "sms_consent": True}
    )
    assert response.status_code == 201
    sent.clear()
    yield response.get_json()["id"], sent
    SmsService.send_sms = original


def url(adventure_id, name):
    return f"/api/admin/adventures/{adventure_id}/{name}"


def test_admin_ops_require_key(client, started):
    adventure_id, _ = started
    for name in ("timeline", "health"):
        assert client.get(url(adventure_id, name)).status_code == 401
    assert client.post(url(adventure_id, "repair"), json={}).status_code == 401
    assert client.get("/api/admin/analytics/questions").status_code == 401


def test_timeline_lists_events_without_personal_data(client, started):
    adventure_id, _ = started
    client.post(url(adventure_id, "resend-current-scene"), headers=HEADERS)
    body = client.get(url(adventure_id, "timeline"), headers=HEADERS).get_json()
    types = {event["type"] for event in body["events"]}
    assert {"adventure_started", "admin_resend_current_scene"} <= types
    event = next(e for e in body["events"] if e["type"] == "admin_resend_current_scene")
    assert len(event["actor"]) == 12 and "test-admin-key" not in str(body)
    assert event["details"]["scene_id"]
    assert PHONE not in str(body)
    assert client.get(url(adventure_id, "timeline") + "?limit=x", headers=HEADERS).status_code == 400


def test_admin_events_are_stored_and_survive_adventure_deletion(client, app, started):
    from app.models.adventure import AdminEvent

    adventure_id, _ = started
    client.patch(
        f"/api/admin/adventures/{adventure_id}", json={"status": "PAYWALL"}, headers=HEADERS
    )
    client.delete(f"/api/admin/adventures/{adventure_id}", headers=HEADERS)
    with app.app_context():
        actions = [e.action for e in AdminEvent.query.filter_by(adventure_id=adventure_id)]
        assert actions == ["update_adventure", "delete_adventure"]
        assert "PAYWALL" in AdminEvent.query.first().details_json

    body = client.get(url(adventure_id, "events"), headers=HEADERS).get_json()
    assert [e["action"] for e in body["events"]] == ["delete_adventure", "update_adventure"]
    assert client.get(url(adventure_id, "events")).status_code in (401, 403)
    assert client.get(url(adventure_id, "events") + "?limit=x", headers=HEADERS).status_code == 400


def test_resend_current_scene_sends_same_scene_without_new_question(client, app, started):
    adventure_id, sent = started
    with app.app_context():
        before = QuestionUsage.query.count()
        scene_id = db.session.get(Adventure, adventure_id).current_scene_id
    response = client.post(url(adventure_id, "resend-current-scene"), headers=HEADERS)
    assert response.status_code == 200
    assert response.get_json()["scene_id"] == scene_id
    assert sent and sent[0][0] == PHONE
    with app.app_context():
        assert QuestionUsage.query.count() == before


def test_denied_requests_are_recorded_without_the_supplied_key(client, app, started):
    from app.models.adventure import AdminEvent

    adventure_id, _ = started
    bad = {"X-Admin-Key": "wrong-key-value"}
    assert client.get(url(adventure_id, "timeline"), headers=bad).status_code == 401
    with app.app_context():
        row = AdminEvent.query.filter_by(action="denied").one()
        assert row.adventure_id == adventure_id
        assert "invalid_admin_key" in row.details_json
        assert "wrong-key-value" not in row.details_json + row.actor


def test_unauthenticated_callers_do_not_share_the_admin_rate_bucket(app):
    from app.admin import admin_rate_key

    app.config["ADMIN_API_KEY"] = "test-admin-key"
    with app.test_request_context(headers={"X-Admin-Key": "test-admin-key"}):
        assert admin_rate_key() == "admin"
    with app.test_request_context(headers={"X-Admin-Key": "nope"}):
        assert admin_rate_key().startswith("anonymous:")


def test_validate_episode_ignores_backup_episodes(app):
    from app.admin import validate_episode_exists

    with app.app_context():
        assert validate_episode_exists("platform13_split_ep1") is None
        assert "does not exist" in validate_episode_exists("platform13_ep1")


def test_resend_requires_active_adventure(client, app, started):
    adventure_id, sent = started
    with app.app_context():
        db.session.get(Adventure, adventure_id).status = AdventureStatus.PAYWALL
        db.session.commit()
    assert client.post(url(adventure_id, "resend-current-scene"), headers=HEADERS).status_code == 409
    assert sent == []


def test_unlock_specific_episode_is_complimentary_and_idempotent(client, app, started):
    adventure_id, sent = started
    endpoint = url(adventure_id, "unlock-episode")
    first = client.post(endpoint, json={"episode_id": "platform13_split_ep5"}, headers=HEADERS)
    assert first.get_json()["status"] == "unlocked"
    again = client.post(endpoint, json={"episode_id": "platform13_split_ep5"}, headers=HEADERS)
    assert again.get_json()["status"] == "already_unlocked"
    assert client.post(endpoint, json={"episode_id": "platform13_split_ep1"}, headers=HEADERS).get_json()["status"] == "free"
    assert client.post(endpoint, json={"episode_id": "nope"}, headers=HEADERS).status_code == 400
    assert client.post(endpoint, json={"episode_id": "x", "extra": 1}, headers=HEADERS).status_code == 400
    with app.app_context():
        unlock = EpisodeUnlock.query.one()
        assert unlock.episode_pass_id is None
    assert sent == []


def test_question_analytics_reports_waiting_adventures(client, app, started):
    adventure_id, _ = started
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.question_attempts = 2
        question_id = adventure.current_question_id
        db.session.commit()
    body = client.get("/api/admin/analytics/questions", headers=HEADERS).get_json()
    row = next(item for item in body["questions"] if item["question_id"] == question_id)
    assert row["times_served"] >= 1
    assert row["waiting_now"] == 1
    assert row["waiting_avg_attempts"] == 2.0


def test_health_detects_and_repairs_broken_state(client, app, started):
    adventure_id, _ = started
    assert client.get(url(adventure_id, "health"), headers=HEADERS).get_json()["healthy"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.current_scene_id = "BOGUS"
        adventure.status = AdventureStatus.RELEASING_EPISODE
        adventure.episode_number = 99
        db.session.commit()
    report = client.get(url(adventure_id, "health"), headers=HEADERS).get_json()
    codes = {item["code"] for item in report["issues"]}
    assert {"invalid_scene", "stuck_releasing", "episode_number_mismatch"} <= codes

    refused = client.post(url(adventure_id, "repair"), json={"fixes": ["overdue_release"]}, headers=HEADERS)
    assert refused.status_code == 400
    fixed = client.post(
        url(adventure_id, "repair"),
        json={"fixes": ["invalid_scene", "stuck_releasing", "episode_number_mismatch"]},
        headers=HEADERS,
    )
    assert fixed.status_code == 200
    assert fixed.get_json()["applied"] == [
        "stuck_releasing", "invalid_scene", "episode_number_mismatch"
    ]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.current_scene_id != "BOGUS"
        assert adventure.episode_number == 1


def test_repair_revokes_consent_for_opted_out_adventure(client, app, started):
    adventure_id, _ = started
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.OPTED_OUT
        db.session.commit()
    report = client.get(url(adventure_id, "health"), headers=HEADERS).get_json()
    assert any(item["code"] == "consent_mismatch" for item in report["issues"])
    client.post(url(adventure_id, "repair"), json={"fixes": ["consent_mismatch"]}, headers=HEADERS)
    with app.app_context():
        assert db.session.get(Adventure, adventure_id).sms_consent is False
