from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, QuestionUsage


def admin_headers(app):
    app.config["ADMIN_API_KEY"] = "test-admin-key"
    return {"X-Admin-Key": "test-admin-key"}


def test_admin_crud_requires_key(client):
    client.application.config["ADMIN_API_KEY"] = "test-admin-key"

    assert client.get("/api/admin/adventures").status_code == 401
    assert client.post("/api/admin/adventures", json={}).status_code == 401


def test_admin_crud_rejects_unconfigured_key(client):
    client.application.config["ADMIN_API_KEY"] = None

    response = client.get("/api/admin/adventures")

    assert response.status_code == 503
    assert "ADMIN_API_KEY" in response.get_json()["error"]


def test_admin_can_send_story_episode_scene_message(client, app, monkeypatch):
    from types import SimpleNamespace

    headers = admin_headers(app)
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: (
            sent.append((phone_number, body))
            or SimpleNamespace(sid="SM_ADMIN", status="queued")
        ),
    )

    response = client.post(
        "/api/admin/messages/send",
        headers=headers,
        json={
            "phone_number": "+44 7850 030537",
            "episode_id": "winter_wonderland_ep1",
            "scene_id": "CWW-S1-E1-S1",
            "player_name": "Robert",
        },
    )

    assert response.status_code == 201
    assert response.get_json()["phone_number"] == "+447850030537"
    assert response.get_json()["question_id"] == "CWW-E1-CHOICE"
    assert "Robert" in sent[0][1]
    assert "[YOUR NAME]" not in sent[0][1]
    assert sent[0][1] == response.get_json()["message"]


def test_admin_send_persists_outbound_metadata(client, app, monkeypatch):
    from types import SimpleNamespace

    from app.models.adventure import SmsMessageLog

    headers = admin_headers(app)
    app.config.update(
        TWILIO_SMS_TEST_MODE=False,
        TWILIO_ACCOUNT_SID="AC123",
        TWILIO_AUTH_TOKEN="token",
        TWILIO_FROM_NUMBER="+15550000000",
    )
    messages = SimpleNamespace(
        create=lambda **kwargs: SimpleNamespace(sid="SM_ADMIN_REAL", status="queued")
    )
    monkeypatch.setattr(
        "app.services.sms_service.twilio_client",
        lambda: SimpleNamespace(messages=messages),
    )
    response = client.post(
        "/api/admin/messages/send",
        headers=headers,
        json={
            "phone_number": "+447700900123",
            "episode_id": "winter_wonderland_ep1",
            "scene_id": "CWW-S1-E1-S1",
        },
    )
    assert response.status_code == 201
    with app.app_context():
        log = SmsMessageLog.query.filter_by(twilio_sid="SM_ADMIN_REAL").one()
        assert log.body_length == len(response.get_json()["message"])
        assert log.direction == "outbound"


def test_admin_send_message_rejects_missing_adventure_content(client, app):
    headers = admin_headers(app)

    response = client.post(
        "/api/admin/messages/send",
        headers=headers,
        json={
            "phone_number": "+447850030537",
            "episode_id": "winter_wonderland_ep1",
            "scene_id": "MISSING",
        },
    )

    assert response.status_code == 404
    assert "not found" in response.get_json()["error"]


def test_create_list_update_and_delete_adventure(client, app):
    headers = admin_headers(app)
    created = client.post(
        "/api/admin/adventures",
        json={
            "phone_number": "+447700900123",
            "player_name": "Alex",
            "episode_id": "platform13_ep1",
            "sms_consent": True,
            "status": "ACTIVE",
        },
        headers=headers,
    )

    assert created.status_code == 201
    adventure_id = created.get_json()["id"]
    listed = client.get("/api/admin/adventures", headers=headers)
    assert listed.status_code == 200
    assert listed.get_json()["adventures"][0]["id"] == adventure_id

    updated = client.patch(
        f"/api/admin/adventures/{adventure_id}",
        json={"status": "PAYWALL", "mistakes": 2},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.get_json()["status"] == "PAYWALL"
    assert updated.get_json()["mistakes"] == 2

    deleted = client.delete(
        f"/api/admin/adventures/{adventure_id}", headers=headers
    )
    assert deleted.status_code == 200
    assert deleted.get_json() == {
        "status": "deleted",
        "adventure_id": adventure_id,
    }
    with app.app_context():
        assert db.session.get(Adventure, adventure_id) is None


def test_admin_api_rejects_invalid_fields_and_values(client, app):
    headers = admin_headers(app)

    unknown = client.post(
        "/api/admin/adventures",
        json={
            "phone_number": "+447700900123",
            "episode_id": "platform13_ep1",
            "secret": "not editable",
        },
        headers=headers,
    )
    invalid_status = client.post(
        "/api/admin/adventures",
        json={
            "phone_number": "+447700900123",
            "episode_id": "platform13_ep1",
            "status": "UNKNOWN",
        },
        headers=headers,
    )

    assert unknown.status_code == 400
    assert "secret" in unknown.get_json()["error"]
    assert invalid_status.status_code == 400
    assert "status must be" in invalid_status.get_json()["error"]


def test_delete_adventure_removes_question_usage(client, app):
    headers = admin_headers(app)
    with app.app_context():
        adventure = Adventure(
            phone_number="+447700900123",
            episode_id="platform13_ep1",
            status=AdventureStatus.ACTIVE,
        )
        db.session.add(adventure)
        db.session.flush()
        db.session.add(
            QuestionUsage(
                phone_number=adventure.phone_number,
                adventure_id=adventure.id,
                question_id="P13-E1-CHOICE",
            )
        )
        db.session.commit()
        adventure_id = adventure.id

    response = client.delete(
        f"/api/admin/adventures/{adventure_id}", headers=headers
    )

    assert response.status_code == 200
    with app.app_context():
        assert QuestionUsage.query.filter_by(
            adventure_id=adventure_id
        ).count() == 0
