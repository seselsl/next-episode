import pytest

from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_twilio_status_callback_updates_delivery(client, app, monkeypatch):
    from app.extensions import db
    from app.models.adventure import SmsDelivery

    with app.app_context():
        db.session.add(
            SmsDelivery(
                twilio_sid="SM123",
                phone_number="+447700900123",
                status="queued",
            )
        )
        db.session.commit()
    app.config.update(
        TWILIO_AUTH_TOKEN="auth-token",
        TWILIO_STATUS_CALLBACK_URL="https://example.test/twilio/status",
    )
    monkeypatch.setattr(
        "app.webhooks.twilio.RequestValidator.validate",
        lambda self, url, params, signature: True,
    )

    response = client.post(
        "/twilio/status",
        data={
            "MessageSid": "SM123",
            "MessageStatus": "undelivered",
            "ErrorCode": "30003",
            "ErrorMessage": "Unreachable destination",
        },
        headers={"X-Twilio-Signature": "valid"},
    )

    assert response.status_code == 200
    with app.app_context():
        delivery = SmsDelivery.query.filter_by(twilio_sid="SM123").one()
        assert delivery.status == "undelivered"
        assert delivery.error_code == 30003


def test_home_renders_quick_start_form(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"Start Free Adventure" in response.data
    assert b"Take the First Journey" in response.data
    assert b"A ticket has appeared in your child's name" in response.data
    assert b"sent by someone who" in response.data
    assert b"What arrives on your phone" in response.data
    assert b"1. The story" in response.data
    assert b"After The Reply" in response.data
    assert b'name="name"' in response.data
    assert b'name="phone_number"' in response.data
    assert b'name="sms_consent"' in response.data
    assert b"Reply STOP to end or HELP" in response.data
    assert b"/privacy" in response.data
    assert b"/terms" in response.data
    assert b"A mystery delivered by message." in response.data
    assert b"building reading, vocabulary, maths, and logic skills naturally" in response.data
    assert b"without feeling like homework" in response.data
    assert b"Together at home" in response.data
    assert b"On the school bus" in response.data
    assert b"Between activities" in response.data
    assert b"Full Season" in response.data
    assert b"Reply NEXT to continue immediately" in response.data
    assert b"Season Pass" in response.data
    assert b"&pound;2.99" in response.data
    assert b"Christmas Mystery" in response.data
    assert b"A festive mystery delivered by message." in response.data
    assert b"A special Christmas delivery has gone missing." in response.data
    assert b"Episode 1 Free" in response.data
    assert b"full adventure for &pound;4.99" in response.data
    assert b"Start Free Adventure" in response.data
    assert b"Episode 1 arrives instantly" in response.data
    assert b"No payment required" in response.data
    assert b"Frequently Asked Questions" in response.data
    assert b"What is Platform 13?" in response.data
    assert b"Do children need their own phone?" in response.data
    assert b"parent's phone works perfectly" in response.data
    assert b"Child's First Name" in response.data
    assert b"Parent's Phone" in response.data
    assert b"Child's Phone" in response.data
    assert b"Christmas Winter Wonderland - Season 1" in response.data
    assert b"Christmas Winter Wonderland - Season 2" in response.data
    assert b'7:13 PM - Official Platform 13 Time' in response.data
    assert b"Timezone detected:" in response.data
    assert b'name="delivery_timezone"' in response.data
    assert b"Is Platform 13 safe?" in response.data
    assert b"approximately 10 minutes" not in response.data


def test_terms_and_privacy_pages_publish_sms_disclosures(client):
    terms = client.get("/terms")
    privacy = client.get("/privacy")

    assert b"Reply STOP" in terms.data
    assert b"aged 16 and over" in terms.data
    assert b"will not be shared or sold to third parties for marketing" in privacy.data
    assert b"support@mockmate.org.uk" in privacy.data


def test_quick_start_requires_consent(client):
    response = client.post(
        "/start",
        data={"name": "Alex", "phone_number": "+447700900123"},
        follow_redirects=True,
    )

    assert b"You must confirm SMS consent" in response.data


def test_quick_start_creates_personalized_adventure(client, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: (
            sent.append((phone_number, body))
            or type("Message", (), {"sid": "SM123", "status": "queued"})()
        ),
    )

    response = client.post(
        "/start",
        data={
            "name": "Alex Smith",
            "phone_number": "+44 7700 900123",
            "sms_consent": "yes",
            "delivery_target": "parent",
            "delivery_time": "18:00",
            "delivery_timezone": "Europe/London",
        },
    )

    assert response.status_code == 302
    assert sent[0][0] == "+447700900123"
    assert "Passenger:\nAlex Smith" in sent[0][1]
    with client.application.app_context():
        from app.models.adventure import Adventure

        adventure = Adventure.query.filter_by(
            phone_number="+447700900123"
        ).one()
        assert adventure.delivery_time == "18:00"
        assert f"/adventure-centre/{adventure.id}/" in response.headers[
            "Location"
        ]

    follow_up = client.get(response.headers["Location"])
    assert b"Twilio accepted the Platform 13 opening message" in follow_up.data


def test_quick_start_reports_skipped_twilio_delivery(client):
    client.application.config["TWILIO_SMS_TEST_MODE"] = False
    response = client.post(
        "/start",
        data={
            "name": "Alex",
            "phone_number": "+447700900123",
            "sms_consent": "yes",
        },
        follow_redirects=True,
    )

    assert b"Twilio SMS is not configured" in response.data


def test_quick_start_reports_active_adventure_reuse(client, monkeypatch):
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: type(
            "Message", (), {"sid": "SM123", "status": "queued"}
        )(),
    )
    form = {
        "name": "Alex",
        "phone_number": "+447700900123",
        "sms_consent": "yes",
    }
    client.post("/start", data=form)

    response = client.post("/start", data=form, follow_redirects=True)

    assert b"already have an active adventure" in response.data


def test_purchase_page_offers_one_299_season_pass(client):
    from app.models.adventure import Adventure
    from app.services.payment_service import PaymentService
    from app.extensions import db

    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000026", "sms_consent": True},
    )
    with client.application.app_context():
        adventure = db.session.get(Adventure, start.get_json()["id"])
        token = PaymentService.create_purchase_token(adventure)

    response = client.get(
        f"/purchase/{start.get_json()['id']}/{token}"
    )

    assert response.status_code == 200
    assert b"Season Pass" in response.data
    assert b"&pound;2.99" in response.data
    assert b"Reply NEXT" in response.data
    assert b"Priority Traveller" not in response.data


def test_christmas_purchase_page_offers_one_whole_season_pass(client):
    from app.models.adventure import Adventure
    from app.services.payment_service import PaymentService
    from app.extensions import db

    start = client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+15550000029",
            "sms_consent": True,
            "episode_id": "winter_wonderland_ep1",
        },
    )
    with client.application.app_context():
        adventure = db.session.get(Adventure, start.get_json()["id"])
        token = PaymentService.create_purchase_token(adventure)

    response = client.get(f"/purchase/{start.get_json()['id']}/{token}")

    assert response.status_code == 200
    assert b"Christmas Mystery Pass" in response.data
    assert b"&pound;4.99" in response.data
    assert b"Unlock the Full Adventure" in response.data
    assert b"Standard Traveller" not in response.data
    assert b"Priority Traveller" not in response.data


def test_quick_start_can_choose_christmas_story(client):
    response = client.post(
        "/start",
        data={
            "name": "Noah",
            "phone_number": "+447700900128",
            "sms_consent": "yes",
            "episode_id": "winter_wonderland_ep1",
        },
    )

    assert response.status_code == 302
    with client.application.app_context():
        from app.models.adventure import Adventure

        adventure = Adventure.query.filter_by(
            phone_number="+447700900128"
        ).one()
        assert adventure.episode_id == "winter_wonderland_ep1"


def test_purchase_page_rejects_invalid_token(client):
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000027", "sms_consent": True},
    )

    response = client.get(
        f"/purchase/{start.get_json()['id']}/invalid",
        follow_redirects=True,
    )

    assert b"invalid or has expired" in response.data


def test_quick_start_twilio_rejection_does_not_leave_active_adventure(
    client, monkeypatch
):
    from twilio.base.exceptions import TwilioRestException

    from app.extensions import db
    from app.models.adventure import Adventure

    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: (_ for _ in ()).throw(
            TwilioRestException(400, "https://example.invalid", "rejected", 21614)
        ),
    )

    response = client.post(
        "/start",
        data={
            "name": "Alex",
            "phone_number": "+447700900123",
            "sms_consent": "yes",
        },
        follow_redirects=True,
    )

    assert b"Twilio could not send" in response.data
    with client.application.app_context():
        assert db.session.query(Adventure).count() == 0


def test_quick_start_rejects_invalid_phone(client):
    response = client.post(
        "/start",
        data={
            "name": "Alex",
            "phone_number": "07700",
            "sms_consent": "yes",
        },
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert b"valid mobile number" in response.data


def test_list_episodes_returns_every_scene_message_and_outcome(client):
    response = client.get("/api/episodes")

    assert response.status_code == 200
    episodes = response.get_json()["episodes"]
    episode_ids = [episode["episode_id"] for episode in episodes]
    assert len(episode_ids) == 21
    assert set(episode_ids) == {
        *[f"platform13_ep{number}" for number in range(1, 8)],
        *[f"winter_wonderland_ep{number}" for number in range(1, 15)],
    }
    assert all(episode["scenes"] for episode in episodes)
    platform_episode = next(
        episode
        for episode in episodes
        if episode["episode_id"] == "platform13_ep1"
    )
    first_scene = platform_episode["scenes"][0]
    assert first_scene["scene_id"] == "P13-E1-S1"
    assert first_scene["message"].startswith("[PLATFORM 13]")
    assert first_scene["correct_answer"] is None
    assert first_scene["correct_message"].startswith("The ticket feels warm")
    assert first_scene["wrong_message"] is None


def test_story_message_lengths_reports_scene_and_delivery_variants(client):
    from app.services.sms_service import SmsService
    from app.services.story_service import StoryService

    response = client.get("/api/episodes/message-lengths")

    assert response.status_code == 200
    episodes = response.get_json()["episodes"]
    assert all(
        message["characters"] == len(message["message"])
        for episode in episodes
        for scene in episode["scenes"]
        for message in scene["messages"]
    )
    episode = next(e for e in episodes if e["episode_id"] == "platform13_ep1")
    story = StoryService()
    source = story.load_episode("platform13_ep1")
    questions = story.question_service_for_episode("platform13_ep1")
    first_question = questions.load_question(source["scenes"][0]["question_id"])
    second_question = questions.load_question(source["scenes"][1]["question_id"])
    opening = episode["scenes"][0]["messages"]
    opening_message = next(m for m in opening if m["kind"] == "scene")
    assert opening_message["message"] == (
        SmsService.format_scene(source["scenes"][0], first_question)
    )
    assert opening_message["encoding"] == "GSM-7"
    assert opening_message["segments"] == 3
    assert opening_message["estimated_uk_cost_gbp"] == "0.12697"
    assert not any(m["kind"] == "retry" for m in opening)

    second = episode["scenes"][1]["messages"]
    assert next(m for m in second if m["kind"] == "transition")["message"] == (
        source["scenes"][0]["on_success"]
        + "\n\n"
        + SmsService.format_scene(source["scenes"][1], second_question)
    )
    assert next(m for m in second if m["kind"] == "retry")["message"] == (
        source["scenes"][1]["on_failure"]
        + "\n\nHint: "
        + second_question["hint"]
        + "\n\n"
        + SmsService.format_question(second_question)
    )
    assert next(m for m in second if m["kind"] == "reminder")["message"] == (
        SmsService.REMINDER_INTRO + "\n\n" + SmsService.format_question(second_question)
    )
    third = episode["scenes"][2]["messages"]
    wrong = next(m for m in third if m["kind"] == "transition_after_second_wrong_answer")
    assert wrong["previous_question_id"] == second_question["question_id"]
    assert wrong["message"].startswith(
        f"Correct answer: {second_question['correct']}) "
        f"{second_question['options'][second_question['correct']]}\n\n"
        f"{source['scenes'][1]['on_success']}\n\n"
    )
    reveal = episode["scenes"][-1]["messages"]
    assert next(m for m in reveal if m["kind"] == "scene")["message"] == (
        source["scenes"][-1]["message"]
    )
    assert any(m["kind"] == "transition" for m in reveal)


@pytest.mark.parametrize(
    ("story_id", "episode_prefix", "episode_count"),
    [
        ("platform13", "platform13_ep", 7),
        ("christmas_winter_wonderland", "winter_wonderland_ep", 14),
    ],
)
def test_story_message_lengths_for_one_story(
    client, story_id, episode_prefix, episode_count
):
    all_episodes = client.get("/api/episodes/message-lengths").get_json()["episodes"]

    response = client.get(f"/api/stories/{story_id}/message-lengths")

    assert response.status_code == 200
    result = response.get_json()
    assert result["story_id"] == story_id
    assert {episode["episode_id"] for episode in result["episodes"]} == {
        f"{episode_prefix}{number}" for number in range(1, episode_count + 1)
    }
    assert result["episodes"] == [
        episode for episode in all_episodes
        if episode["episode_id"].startswith(episode_prefix)
    ]


def test_story_message_lengths_rejects_unknown_story(client):
    response = client.get("/api/stories/missing/message-lengths")

    assert response.status_code == 404
    assert "missing" in response.get_json()["error"]


@pytest.mark.parametrize(
    ("text", "encoding", "segments"),
    [
        ("", "GSM-7", 0),
        ("a" * 160, "GSM-7", 1),
        ("a" * 161, "GSM-7", 2),
        ("a" * 306, "GSM-7", 2),
        ("a" * 307, "GSM-7", 3),
        ("^" * 80, "GSM-7", 1),
        ("^" * 153, "GSM-7", 3),
        ("\u00e9\u20ac", "GSM-7", 1),
        ("`" * 70, "UCS-2", 1),
        ("`" * 71, "UCS-2", 2),
        ("\U0001f600" * 35, "UCS-2", 1),
        ("\U0001f600" * 67, "UCS-2", 3),
    ],
)
def test_sms_segment_estimates(text, encoding, segments):
    from app.services.story_message_lengths import estimate_sms_segments

    assert estimate_sms_segments(text) == {
        "encoding": encoding,
        "segments": segments,
    }


@pytest.mark.parametrize(
    ("text", "cost"),
    [
        ("", "0.00000"),
        ("a" * 160, "0.04232"),
        ("a" * 161, "0.08465"),
        ("a" * 307, "0.12697"),
        ("a" * 460, "0.16930"),
    ],
)
def test_story_message_uk_cost_estimates(text, cost):
    from app.services.story_message_lengths import _message

    assert _message("scene", text)["estimated_uk_cost_gbp"] == cost


def test_story_message_lengths_includes_randomized_questions():
    from types import SimpleNamespace

    from app.services.story_message_lengths import episode_message_lengths

    questions = [
        {
            "question_id": question_id,
            "type": "pattern",
            "question": text,
            "options": {"A": "yes", "B": "no"},
            "correct": "A",
            "hint": "Try again",
        }
        for question_id, text in [("one", "Short?"), ("two", "Longer?")]
    ]
    episode = {
        "episode_id": "test_ep1",
        "title": "Test",
        "scenes": [{
            "scene_id": "S1",
            "message": "Scene",
            "question_type": "pattern",
            "difficulty": 1,
            "on_success": "Success",
            "on_failure": "Failure",
        }],
    }
    result = episode_message_lengths(
        episode, SimpleNamespace(list_questions=lambda: questions)
    )
    messages = result["scenes"][0]["messages"]
    assert {m["question_id"] for m in messages if m["kind"] == "scene"} == {
        "one", "two"
    }
    assert {m["question_id"] for m in messages if m["kind"] == "completion_after_second_wrong_answer"} == {
        "one", "two"
    }


def test_get_episode_scene_returns_message_and_outcomes(client):
    response = client.get("/api/episodes/platform13_ep1/scenes/P13-E1-S2")

    assert response.status_code == 200
    scene = response.get_json()
    assert scene["scene_id"] == "P13-E1-S2"
    assert scene["randomized"] is False
    assert scene["question_id"] == "MP_LETTER_001"
    assert scene["correct_answer"]["key"] == "B"
    assert "on success" not in scene
    assert scene["correct_message"].startswith("The porter unlocks")
    assert scene["wrong_message"].startswith("The porter turns")


def test_get_episode_scene_by_scene_id_without_api_prefix(client):
    response = client.get("/episodes/P13-E1-S1")

    assert response.status_code == 200
    scene = response.get_json()
    assert scene["episode_id"] == "platform13_ep1"
    assert scene["scene_id"] == "P13-E1-S1"
    assert scene["message"].startswith("[PLATFORM 13]")
    assert scene["correct_answer"] is None
    assert scene["correct_message"]
    assert scene["wrong_message"] is None


def test_get_episode_scene_returns_not_found(client):
    response = client.get("/api/episodes/platform13_ep1/scenes/missing")

    assert response.status_code == 404
    assert "missing" in response.get_json()["error"]


def test_start_and_get_adventure(client):
    response = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000010", "sms_consent": True},
    )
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
        json={
            "phone_number": phone_number,
            "episode_id": "platform13_ep1",
            "sms_consent": True,
        },
    )

    first_scene = StoryService().get_first_scene("platform13_ep1")
    assert response.status_code == 201
    assert len(sent) == 1
    assert sent[0][0] == phone_number
    assert sent[0][1].startswith(first_scene["message"])
    assert "Reply A/B/C" in sent[0][1]


def test_start_requires_phone(client):
    response = client.post("/api/adventures/start", json={})
    assert response.status_code == 400


def test_start_api_requires_sms_consent(client):
    response = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000010"},
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "sms_consent must be true"


def test_start_api_rejects_invalid_timezone(client):
    response = client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+15550000029",
            "sms_consent": True,
            "delivery_timezone": "Not/A_Timezone",
        },
    )

    assert response.status_code == 400
    assert "valid IANA timezone" in response.get_json()["error"]


def test_stop_keyword_opts_player_out(client):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000022", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000022", "Body": "STOP"},
    )

    assert response.status_code == 200
    assert response.get_json()["status"] == "KEYWORD"
    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        assert adventure.status == AdventureStatus.OPTED_OUT
        assert adventure.sms_consent is False
        assert adventure.opted_out_at is not None


def test_help_keyword_does_not_change_adventure(client):
    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000023", "sms_consent": True},
    )

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000023", "Body": "HELP"},
    )

    assert response.status_code == 200
    assert "support@mockmate.org.uk" in response.get_json()["message"]


def test_twilio_inbound_processes_replies(client, caplog):
    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000017", "sms_consent": True},
    )

    with caplog.at_level("INFO"):
        response = client.post(
            "/twilio/inbound",
            data={
                "From": "+15550000017",
                "Body": "A",
                "MessageSid": "SM123",
            },
        )

    assert response.status_code == 200
    assert response.mimetype == "text/xml"
    assert "<Response" in response.get_data(as_text=True)
    assert "A" in caplog.text
    with client.application.app_context():
        from app.models.adventure import Adventure

        adventure = Adventure.query.filter_by(
            phone_number="+15550000017"
        ).one()
        assert adventure.current_scene_id == "P13-E1-S2"


def test_twilio_valid_reply(client, app):
    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000011", "sms_consent": True},
    )
    response = client.post("/twilio/reply", data={"From": "+15550000011", "Body": "A"})
    assert response.status_code == 200
    assert response.get_json()["current_scene_id"] == "P13-E1-S2"


def test_twilio_reply_accepts_whatsapp_sender_format(client):
    client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+44 7700 900123",
            "sms_consent": True,
        },
    )

    response = client.post(
        "/twilio/reply",
        data={"From": "whatsapp:+447700900123", "Body": "A"},
    )

    assert response.status_code == 200
    assert response.get_json()["current_scene_id"] == "P13-E1-S2"


def test_twilio_reply_uses_waid_when_from_is_unavailable(client):
    client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+447700900124",
            "sms_consent": True,
        },
    )

    response = client.post(
        "/twilio/reply",
        data={"WaId": "447700900124", "Body": "A", "MessageSid": "SM124"},
    )

    assert response.status_code == 200
    assert response.mimetype == "text/xml"
    with client.application.app_context():
        from app.models.adventure import Adventure

        adventure = Adventure.query.filter_by(
            phone_number="+447700900124"
        ).one()
        assert adventure.current_scene_id == "P13-E1-S2"


def test_twilio_reply_matches_legacy_formatted_phone_number(client):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000030", "sms_consent": True},
    )
    with client.application.app_context():
        adventure = db.session.get(Adventure, start.get_json()["id"])
        adventure.phone_number = "+1 (555) 000-0030"
        db.session.commit()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000030", "Body": "A"},
    )

    assert response.status_code == 200
    assert response.get_json()["current_scene_id"] == "P13-E1-S2"


def test_sms_alias_receives_twilio_reply(client):
    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000024", "sms_consent": True},
    )

    response = client.post(
        "/sms",
        data={"From": "+15550000024", "Body": "A"},
    )

    assert response.status_code == 200
    assert response.get_json()["current_scene_id"] == "P13-E1-S2"


def test_twilio_originated_reply_returns_valid_twiml(client):
    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000025", "sms_consent": True},
    )

    response = client.post(
        "/twilio/reply",
        data={
            "From": "+15550000025",
            "Body": "A",
            "MessageSid": "SM123",
        },
    )

    assert response.status_code == 200
    assert response.mimetype == "text/xml"
    assert "<Response" in response.get_data(as_text=True)


def test_correct_reply_sends_success_and_next_scene_in_one_sms(client, app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append((phone_number, body)),
    )
    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000013", "sms_consent": True},
    )
    sent.clear()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000013", "Body": "A"},
    )

    assert response.status_code == 200
    assert len(sent) == 1
    assert "The ticket feels warm." in sent[0][1]
    assert "The next evening" in sent[0][1]


def test_twilio_unknown_phone(client):
    response = client.post("/twilio/reply", data={"From": "+15550009999", "Body": "A"})
    assert response.status_code == 404


def test_buy_logs_story_and_database_context(client, monkeypatch, caplog):
    client.application.config["PUBLIC_BASE_URL"] = "https://next.example"
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: (
            sent.append((phone_number, body))
            or type("Message", (), {"sid": "SM_BUY", "status": "queued"})()
        ),
    )
    client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+447999381298",
            "sms_consent": True,
            "episode_id": "platform13_ep1",
        },
    )
    sent.clear()

    with caplog.at_level("INFO"):
        response = client.post(
            "/twilio/reply",
            data={"From": "+447999381298", "Body": "BUY"},
        )

    assert response.status_code == 200
    assert "BUY/NEXT purchase options sent" in caplog.text
    assert "world=platform13" in caplog.text
    assert "season=1" in caplog.text
    assert "episode=platform13_ep1" in caplog.text
    assert "scene=P13-E1-S1" in caplog.text
    assert "adventure_changed=False" in caplog.text


def test_twilio_wrong_answer_returns_retry(client):
    from app.extensions import db
    from app.models.adventure import Adventure

    client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000012", "sms_consent": True},
    )
    client.post("/twilio/reply", data={"From": "+15550000012", "Body": "A"})
    with client.application.app_context():
        adventure = Adventure.query.filter_by(phone_number="+15550000012").one()
        question = AdventureService().load_current_question(adventure)
        wrong = next(
            key for key in question["options"] if key != question["correct"]
        )
    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000012", "Body": wrong},
    )
    assert response.status_code == 200
    assert response.get_json()["answer_result"] == "retry"
    assert response.get_json()["status"] == AdventureStatus.ACTIVE


@pytest.mark.parametrize("command", ["BUY", "NEXT"])
def test_purchase_command_directs_user_to_website(
    client, app, monkeypatch, command
):
    from app.extensions import db
    from app.models.adventure import Adventure

    sent = []
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000018", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.status = AdventureStatus.PAYWALL
        adventure.current_scene_id = "P13-E1-S2"
        db.session.commit()

    app.config["PUBLIC_BASE_URL"] = "https://next.example"
    monkeypatch.setattr(
        "app.webhooks.twilio.SmsService.send_sms",
        lambda self, phone_number, body: sent.append((phone_number, body)),
    )
    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000018", "Body": command},
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "status": "ADVENTURE_CENTRE",
        "website": "https://next.example",
        "season": 1,
    }
    assert sent == [
        (
            "+15550000018",
            (
                "Choose your Platform 13 Season 1 package in the "
                "Adventure Centre on the Next Episode website. "
                "Enter your mobile number at checkout."
            ),
        )
    ]
    assert "purchase/" not in sent[0][1]
    assert "http" not in sent[0][1]


def test_checkout_finds_latest_adventure_by_phone(client):
    from datetime import datetime, timedelta, timezone

    from app.extensions import db
    from app.models.adventure import Adventure

    with client.application.app_context():
        first = Adventure(
            phone_number="+447999381298",
            episode_id="platform13_ep1",
            started_at=(
                datetime.now(timezone.utc) - timedelta(days=1)
            ).replace(tzinfo=None),
        )
        latest = Adventure(
            phone_number="+447999381298",
            episode_id="winter_wonderland_ep1",
            player_name="Lili",
            started_at=datetime.now(timezone.utc).replace(tzinfo=None),
        )
        db.session.add_all([first, latest])
        db.session.commit()
        latest_id = latest.id

    response = client.post(
        "/checkout",
        data={"phone_number": "07999 381298"},
    )

    assert response.status_code == 302
    assert f"/adventure-centre/{latest_id}/" in response.headers["Location"]


def test_checkout_entry_page_explains_web_only_purchases(client):
    response = client.get("/checkout")

    assert response.status_code == 200
    assert b"Adventure Centre" in response.data
    assert b"No purchases are made by SMS" in response.data


def test_adventure_centre_groups_seasons_and_collection(client):
    start = client.post(
        "/api/adventures/start",
        json={
            "phone_number": "+15550000033",
            "sms_consent": True,
            "episode_id": "winter_wonderland_ep1",
        },
    )
    from app.services.payment_service import PaymentService
    from app.models.adventure import Adventure
    from app.extensions import db

    with client.application.app_context():
        adventure = db.session.get(Adventure, start.get_json()["id"])
        token = PaymentService.create_purchase_token(adventure)

    response = client.get(f"/adventure-centre/{adventure.id}/{token}")

    assert response.status_code == 200
    assert b"Available Seasons" in response.data
    assert b"Christmas Winter Wonderland - Season 1" in response.data
    assert b"Christmas Winter Wonderland - Season 2" in response.data
    assert b"Seasons 1, 2" in response.data
    assert b"Buy 2 Remaining Seasons" in response.data


def test_buy_reports_missing_stripe_configuration(client, app):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000021", "sms_consent": True},
    )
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
    assert "PUBLIC_BASE_URL" in response.get_json()["error"]


def test_resume_reply_is_not_a_question_in_new_flow(client, app):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000015", "sms_consent": True},
    )

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000015", "Body": " resume "},
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "INVALID"


def test_other_reply_does_not_clear_penalty(client, app):
    from app.extensions import db
    from app.models.adventure import Adventure

    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000016", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000016", "Body": "A"},
    )

    assert response.get_json()["answer_result"] == "correct"


def test_final_correct_reply_completes_with_reveal_message(client, monkeypatch):
    from app.extensions import db
    from app.models.adventure import Adventure

    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    start = client.post(
        "/api/adventures/start",
        json={"phone_number": "+15550000014", "sms_consent": True},
    )
    adventure_id = start.get_json()["id"]
    with client.application.app_context():
        adventure = db.session.get(Adventure, adventure_id)
        adventure.current_scene_id = "P13-E1-S5"
        adventure.purchased = True
        from app.models.adventure import SeasonPurchase
        db.session.add(
            SeasonPurchase(
                phone_number=adventure.phone_number,
                world="platform13",
                season=1,
                package="standard",
                amount_pence=299,
                currency="gbp",
            )
        )
        scene = AdventureService().story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        question = AdventureService().select_scene_question(adventure, scene)
        db.session.commit()

    response = client.post(
        "/twilio/reply",
        data={"From": "+15550000014", "Body": question["correct"]},
    )

    assert response.get_json()["status"] == AdventureStatus.WAITING_EPISODE
    assert "FRONT PAGE" in sent[-1]


def test_metrics_expose_plan_success_rates(client):
    response = client.get("/api/metrics")

    assert response.status_code == 200
    metrics = response.get_json()
    assert {
        "episode_completion_rate",
        "question_completion_rate",
        "hint_usage_rate",
        "season_completion_rate",
        "purchase_conversion_rate",
        "package_purchases",
        "package_episode_completions",
    }.issubset(metrics)
