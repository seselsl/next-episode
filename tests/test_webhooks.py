from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_list_episodes_returns_every_scene_message_and_outcome(client):
    response = client.get("/api/episodes")

    assert response.status_code == 200
    episodes = response.get_json()["episodes"]
    assert [episode["episode_id"] for episode in episodes] == [
        "platform13_ep1",
        "platform13_ep2",
        "platform13_ep3",
    ]
    assert all(episode["scenes"] for episode in episodes)
    first_scene = episodes[0]["scenes"][0]
    assert first_scene["scene_id"] == "P13-E1-S1"
    assert first_scene["message"].startswith("🚂 PLATFORM 13")
    assert first_scene["correct_answer"] == {
        "key": "A",
        "text": "Keep the ticket",
    }
    assert first_scene["correct_message"].startswith("✅ The ticket")
    assert first_scene["wrong_message"].startswith("⚠️ The ticket")


def test_get_episode_scene_returns_message_and_outcomes(client):
    response = client.get("/api/episodes/platform13_ep1/scenes/P13-E1-S2")

    assert response.status_code == 200
    scene = response.get_json()
    assert scene["scene_id"] == "P13-E1-S2"
    assert scene["correct_answer"] == {
        "key": "C",
        "text": "The witness",
    }
    assert "on success" not in scene
    assert scene["correct_message"].startswith("✅ A hidden staircase")
    assert scene["wrong_message"].startswith("❌ The porter")


def test_get_episode_scene_by_scene_id_without_api_prefix(client):
    response = client.get("/episodes/P13-E1-S1")

    assert response.status_code == 200
    scene = response.get_json()
    assert scene["episode_id"] == "platform13_ep1"
    assert scene["scene_id"] == "P13-E1-S1"
    assert scene["message"].startswith("🚂 PLATFORM 13")
    assert scene["correct_answer"]["key"] == "A"
    assert scene["correct_message"]
    assert scene["wrong_message"]


def test_get_episode_scene_returns_not_found(client):
    response = client.get("/api/episodes/platform13_ep1/scenes/missing")

    assert response.status_code == 404
    assert "missing" in response.get_json()["error"]


def test_start_and_get_adventure(client):
    response = client.post("/api/adventures/start", json={"phone_number": "+15550000010"})
    assert response.status_code == 201
    adventure_id = response.get_json()["id"]
    get_response = client.get(f"/api/adventures/{adventure_id}")
    assert get_response.status_code == 200
    assert get_response.get_json()["episode_id"] == "platform13_ep1"


def test_start_adventure_sends_episode_one_scene_one_message(client, monkeypatch):
    from app.services.story_service import StoryService

    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append((phone_number, body)),
    )
    phone_number = "+15550000019"

    response = client.post(
        "/api/adventures/start",
        json={"phone_number": phone_number, "episode_id": "platform13_ep1"},
    )

    first_scene = StoryService().get_first_scene("platform13_ep1")
    assert response.status_code == 201
    assert sent == [(phone_number, first_scene["message"])]


def test_start_requires_phone(client):
    response = client.post("/api/adventures/start", json={})
    assert response.status_code == 400


def test_twilio_inbound_logs_and_replies_with_twiml(client, caplog):
    with caplog.at_level("INFO"):
        response = client.post(
            "/twilio/inbound",
            data={"From": "+15550000017", "Body": "Hello Platform 13"},
        )

    assert response.status_code == 200
    assert response.mimetype == "text/xml"
    assert "Thanks for your message: Hello Platform 13" in response.get_data(as_text=True)
    assert "Hello Platform 13" in caplog.text


def test_twilio_valid_reply(client, app):
    client.post("/api/adventures/start", json={"phone_number": "+15550000011"})
    response = client.post("/twilio/reply", data={"From": "+15550000011", "Body": "A"})
    assert response.status_code == 200
    assert response.get_json()["current_scene_id"] == "P13-E1-S2"


def test_correct_reply_sends_success_and_next_scene_in_one_sms(client, app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append((phone_number, body)),
    )
    client.post("/api/adventures/start", json={"phone_number": "+15550000013"})
    sent.clear()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000013", "Body": "A"},
    )

    assert response.status_code == 200
    assert len(sent) == 1
    assert "✅ The ticket feels strangely warm." in sent[0][1]
    assert "🚂 The next evening you return." in sent[0][1]


def test_twilio_unknown_phone(client):
    response = client.post("/twilio/reply", data={"From": "+15550009999", "Body": "A"})
    assert response.status_code == 404


def test_twilio_wrong_answer(client):
    client.post("/api/adventures/start", json={"phone_number": "+15550000012"})
    response = client.post("/twilio/reply", data={"From": "+15550000012", "Body": "C"})
    assert response.status_code == 200
    assert response.get_json()["status"] == AdventureStatus.PENALTY


def test_buy_sends_checkout_url(client, app, monkeypatch):
    from types import SimpleNamespace

    from app.extensions import db
    from app.models.adventure import Adventure

    sent = []
    start = client.post("/api/adventures/start", json={"phone_number": "+15550000018"})
    adventure_id = start.get_json()["id"]
    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        adventure.current_scene_id = "P13-E1-S2"
        db.session.commit()

    monkeypatch.setattr(
        "app.webhooks.twilio.PaymentService.create_checkout_session",
        lambda self, adventure: SimpleNamespace(url="https://checkout.example/session"),
    )
    monkeypatch.setattr(
        "app.webhooks.twilio.SmsService.send_sms",
        lambda self, phone_number, body: sent.append((phone_number, body)),
    )
    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000018", "Body": "BUY"},
    )

    assert response.status_code == 200
    assert response.get_json()["checkout_url"] == "https://checkout.example/session"
    assert sent == [
        (
            "+15550000018",
            "Complete your Episode 1 purchase: https://checkout.example/session",
        )
    ]


def test_buy_reports_missing_stripe_configuration(client, app):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post("/api/adventures/start", json={"phone_number": "+15550000021"})
    adventure_id = start.get_json()["id"]
    with app.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        adventure.current_scene_id = "P13-E1-S2"
        db.session.commit()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000021", "Body": "BUY"},
    )

    assert response.status_code == 503
    assert "STRIPE_PRICE_ID" in response.get_json()["error"]


def test_resume_clears_penalty_and_resends_current_scene(client, app, monkeypatch):
    from app.extensions import db
    from app.models.adventure import Adventure

    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    start = client.post("/api/adventures/start", json={"phone_number": "+15550000015"})
    adventure_id = start.get_json()["id"]
    sent.clear()

    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        scene = AdventureService().story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        AdventureService().apply_penalty(adventure, scene["on_failure"])
    sent.clear()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000015", "Body": " resume "},
    )
    adventure_data = response.get_json()

    assert response.status_code == 200
    assert adventure_data["status"] == AdventureStatus.ACTIVE
    assert adventure_data["mistakes"] == 1
    assert adventure_data["next_available_at"] is None
    assert len(sent) == 1
    assert "🚂 PLATFORM 13" in sent[0]


def test_other_reply_does_not_clear_penalty(client, app):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post("/api/adventures/start", json={"phone_number": "+15550000016"})
    adventure_id = start.get_json()["id"]
    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        scene = AdventureService().story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        AdventureService().apply_penalty(adventure, scene["on_failure"])

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000016", "Body": "A"},
    )

    assert response.get_json()["status"] == AdventureStatus.PENALTY


def test_final_correct_reply_completes_with_on_success_message(client, monkeypatch):
    from app.extensions import db
    from app.models.adventure import Adventure

    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    start = client.post("/api/adventures/start", json={"phone_number": "+15550000014"})
    adventure_id = start.get_json()["id"]
    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.current_scene_id = "P13-E1-S5"
        db.session.commit()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000014", "Body": "NEXT"},
    )

    assert response.get_json()["status"] == AdventureStatus.COMPLETED
    assert sent[-1].startswith("✅ Future You smiles.")
