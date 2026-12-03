from datetime import datetime, timedelta, timezone

import pytest

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    QuestionUsage,
    EpisodeCompletion,
)
from app.services.adventure_service import AdventureService, REMINDER_MINUTES
from app.services.episode_pass_service import PASS_7_EPISODES, create_pass


def choose_wrong(question):
    return next(key for key in question["options"] if key != question["correct"])


def start_split_episode_two(service, adventure):
    create_pass(
        adventure.phone_number, "platform13", 1, PASS_7_EPISODES,
        f"cs_test_{adventure.id}",
    )
    db.session.commit()
    service.process_answer(adventure, "B")
    assert service.request_next_episode(adventure) == "started"


def test_split_sequence_waits_for_episode_six_answer(app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        phone = "+15550000031"
        adventure = service.create_adventure(phone)
        assert adventure.episode_id == "platform13_split_ep1"
        assert service.process_answer(adventure, "B") == "correct"
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert service.request_next_episode(adventure) == "purchase_required"
        purchase = create_pass(phone, "platform13", 1, PASS_7_EPISODES, "cs_split")
        db.session.commit()
        assert service.request_next_episode(adventure) == "started"
        assert adventure.episode_id == "platform13_split_ep2"
        assert purchase.remaining == 6
        for number in range(2, 6):
            question = service.load_current_question(adventure)
            service.process_answer(adventure, question["correct"])
            assert adventure.status == AdventureStatus.WAITING_EPISODE
            assert service.request_next_episode(adventure) == "started"
            assert adventure.episode_id == f"platform13_split_ep{number + 1}"
        assert adventure.status == AdventureStatus.ACTIVE
        assert purchase.remaining == 2
        assert adventure.current_question_id == "MP_DOUBLE_001"
        assert "4, 8, 16, 32, ?" in sent[-1]
        assert service.process_answer(adventure, "C") == "correct"
        assert adventure.status == AdventureStatus.ACTIVE
        assert adventure.completed_at is None
        assert adventure.next_available_at is None
        assert sum("END OF EPISODE 6" in message for message in sent) == 1
        assert service.process_answer(adventure, "A") == "awaiting_continuation"
        assert "Your answer has been recorded" in sent[-1]
        assert EpisodeCompletion.query.filter_by(
            adventure_id=adventure.id, episode_id="platform13_split_ep6"
        ).count() == 1
        assert service.request_next_episode(adventure) == "started"
        assert adventure.episode_id == "platform13_split_ep7"
        assert purchase.remaining == 1
        assert service.process_answer(adventure, "A") == "correct"
        assert service.request_next_episode(adventure) == "started"
        assert adventure.episode_id == "platform13_split_ep8"
        assert purchase.remaining == 0
        question = service.load_current_question(adventure)
        assert service.process_answer(adventure, question["correct"]) == "correct"
        assert service.request_next_episode(adventure) == "purchase_required"
        assert adventure.status == AdventureStatus.PAYWALL

        renewal = create_pass(phone, "platform13", 1, PASS_7_EPISODES, "cs_split_renewal")
        db.session.commit()
        for number in range(9, 13):
            assert service.request_next_episode(adventure) == "started"
            assert adventure.episode_id == f"platform13_split_ep{number}"
            if number < 12:
                question = service.load_current_question(adventure)
                assert service.process_answer(adventure, question["correct"]) == "correct"
                assert adventure.status == AdventureStatus.WAITING_EPISODE
                assert adventure.next_episode_available_at is not None
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert renewal.remaining == 3
        assert "END OF EPISODE 12" in sent[-1]
        assert "Reply NEXT" in sent[-1]
        for number in range(13, 16):
            assert service.request_next_episode(adventure) == "started"
            assert adventure.episode_id == f"platform13_split_ep{number}"
            question = service.load_current_question(adventure)
            if number == 14:
                assert service.process_answer(adventure, choose_wrong(question)) == "continued"
                assert "Hint:" in sent[-1]
                assert "Correct answer:" in sent[-1]
            else:
                answer = "A" if question["type"] == "story_choice" else question["correct"]
                assert service.process_answer(adventure, answer) == "correct"
            assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert renewal.remaining == 0
        assert service.request_next_episode(adventure) == "purchase_required"
        final_pass = create_pass(phone, "platform13", 1, PASS_7_EPISODES, "cs_split_final")
        db.session.commit()
        for number in range(16, 19):
            assert service.request_next_episode(adventure) == "started"
            assert adventure.episode_id == f"platform13_split_ep{number}"
            if number < 18:
                question = service.load_current_question(adventure)
                assert service.process_answer(adventure, question["correct"]) == "correct"
                assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.status == AdventureStatus.COMPLETED
        assert final_pass.remaining == 4
        assert "END OF EPISODE 18" in sent[-1]


def test_episode_six_wrong_answers_keep_adventure_active(app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000033")
        episode = service.story_service.load_episode("platform13_split_ep6")
        adventure.episode_id = episode["episode_id"]
        adventure.episode_number = 6
        adventure.current_scene_id = episode["scenes"][0]["scene_id"]
        adventure.current_question_id = None
        service.select_scene_question(adventure, episode["scenes"][0])
        db.session.commit()

        assert service.process_answer(adventure, "A") == "retry"
        assert "Hint:" in sent[-1]
        assert adventure.status == AdventureStatus.ACTIVE
        assert service.process_answer(adventure, "A") == "continued"
        assert "64" in sent[-1]
        assert adventure.status == AdventureStatus.ACTIVE
        assert adventure.completed_at is None
        assert adventure.current_question_id is None
        assert adventure.questions_answered == 1
        assert service.process_answer(adventure, "C") == "awaiting_continuation"
        assert adventure.questions_answered == 1
        assert EpisodeCompletion.query.filter_by(
            adventure_id=adventure.id, episode_id="platform13_split_ep6"
        ).count() == 1
        assert service.request_next_episode(adventure) == "purchase_required"
        assert adventure.status == AdventureStatus.PAYWALL


def test_existing_platform13_adventure_is_reused_and_keeps_legacy_story(app):
    with app.app_context():
        phone = "+15550000032"
        adventure = Adventure(
            phone_number=phone,
            episode_id="platform13_ep1",
            current_scene_id="P13-E1-S1",
            status=AdventureStatus.ACTIVE,
            sms_consent=True,
        )
        db.session.add(adventure)
        db.session.commit()
        service = AdventureService()
        reused = service.create_adventure(phone, sms_consent=True)
        assert reused.id == adventure.id
        assert reused.episode_id == "platform13_ep1"
        assert service.process_answer(reused, "A") == "correct"
        assert reused.current_scene_id == "P13-E1-S2"
        assert reused.status == AdventureStatus.ACTIVE


@pytest.mark.parametrize("answer", ["A", "C"])
def test_opening_wrong_answer_sends_one_combined_message_and_completes(
    app, monkeypatch, answer
):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000001")
        assert "3, 8, 15, 24, ?" in sent[-1]
        sent.clear()
        assert service.process_answer(adventure, answer) == "continued"
        assert sent == [
            "The ticket waits beneath the station lights.\n\n"
            "Hint: Look at the difference between neighbouring numbers.\n\n"
            "Correct answer: B) 35\n\n"
            "Look between Platforms 8 and 9 tomorrow at 7:13 PM.\n\n"
            "Reply NEXT to start the next episode immediately (episode pass required)."
        ]
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.episode_id == "platform13_split_ep1"
        assert adventure.next_available_at is None
        assert adventure.current_question_id is None
        assert (adventure.mistakes, adventure.hints_used, adventure.questions_answered) == (1, 1, 1)
        assert EpisodeCompletion.query.filter_by(adventure_id=adventure.id).count() == 1


def test_opening_correct_answer_preserves_success_message(app, monkeypatch):
    sent = []
    monkeypatch.setattr("app.services.sms_service.SmsService.send_sms",
                        lambda self, phone_number, body: sent.append(body))
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000072")
        assert service.process_answer(adventure, "B") == "correct"
        assert sent[-1].startswith("The ticket feels warm. New writing appears:")
        assert adventure.status == AdventureStatus.WAITING_EPISODE


def test_existing_opening_choice_remains_valid_after_question_change(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000073")
        adventure.current_question_id = "P13-E1-CHOICE"
        db.session.commit()
        assert service.process_answer(adventure, "A") == "correct"
        assert adventure.status == AdventureStatus.WAITING_EPISODE


def test_first_wrong_answer_sends_hint_and_allows_immediate_retry(app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000002")
        start_split_episode_two(service, adventure)
        question = service.load_current_question(adventure)
        scene = service.story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        sent.clear()

        result = service.process_answer(adventure, choose_wrong(question))

        assert result == "retry"
        assert adventure.status == AdventureStatus.ACTIVE
        assert adventure.question_attempts == 1
        assert adventure.mistakes == 1
        assert adventure.hints_used == 1
        assert adventure.current_scene_id == "P13-E1-S2"
        assert scene["on_failure"] in sent[0]
        assert "Hint:" in sent[0]
        assert question["question"] in sent[0]


def test_second_wrong_answer_reveals_answer_and_continues(app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000006")
        start_split_episode_two(service, adventure)
        question = service.load_current_question(adventure)
        service.process_answer(adventure, choose_wrong(question))
        sent.clear()

        result = service.process_answer(adventure, choose_wrong(question))

        assert result == "continued"
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.current_scene_id == "P13-E1-S2"
        assert "Correct answer:" in sent[-1]


def test_free_episode_requires_pass_for_next_episode(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000005")
        assert service.process_answer(adventure, "B") == "correct"
        assert service.request_next_episode(adventure) == "purchase_required"
        assert adventure.status == AdventureStatus.PAYWALL


def test_question_reminder_deadline_is_ten_minutes(app):
    app.config["REMINDERS_ENABLED"] = True
    with app.app_context():
        adventure = AdventureService().create_adventure("+15550000007")
        assert adventure.next_available_at is not None
        started_at = adventure.started_at.replace(tzinfo=None)
        expected = started_at + timedelta(minutes=REMINDER_MINUTES)
        assert abs((adventure.next_available_at - expected).total_seconds()) < 2


def test_question_history_prevents_repeat_for_player(app):
    with app.app_context():
        service = AdventureService()
        episode_one = service.create_adventure("+15550000008")
        first_question_id = episode_one.current_question_id
        start_split_episode_two(service, episode_one)
        assert episode_one.current_question_id != first_question_id
        usage = QuestionUsage.query.filter_by(
            phone_number="+15550000008"
        ).all()
        assert first_question_id in [item.question_id for item in usage]


def test_invalid_answer_does_not_change_attempts(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000003")
        assert service.process_answer(adventure, "Z") == "invalid"
        assert adventure.question_attempts == 0


def test_scheduler_sends_question_only_without_story_or_hint(app, monkeypatch):
    from app.scheduler.jobs import send_reminders

    app.config["REMINDERS_ENABLED"] = True
    class DaytimeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 1, 10, 12, 0)
            return value.replace(tzinfo=tz) if tz else value

    sent = []
    monkeypatch.setattr(
        "app.services.adventure_service.datetime", DaytimeDatetime
    )
    monkeypatch.setattr("app.scheduler.jobs.datetime", DaytimeDatetime)
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000009")
        scene = service.story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        question = service.load_current_question(adventure)
        adventure.next_available_at = service._utc_now()
        db.session.commit()
        sent.clear()

        send_reminders(app)

        db.session.refresh(adventure)
        assert len(sent) == 1
        assert "The train is still waiting" in sent[0]
        assert "Come back and help us crack the case!" in sent[0]
        assert question["question"] in sent[0]
        assert "Hint:" not in sent[0]
        assert scene["message"] not in sent[0]
        assert adventure.next_available_at is None


def test_scheduler_reschedules_reminder_when_sms_fails(app, monkeypatch):
    from app.scheduler.jobs import send_reminders

    app.config["REMINDERS_ENABLED"] = True
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000009")
        adventure.next_available_at = service._utc_now()
        db.session.commit()
        monkeypatch.setattr(
            "app.services.sms_service.SmsService.send_sms",
            lambda self, phone_number, body: (_ for _ in ()).throw(
                RuntimeError("provider unavailable")
            ),
        )

        send_reminders(app)

        db.session.refresh(adventure)
        assert adventure.next_available_at is not None
        assert adventure.next_available_at > service._utc_now()


def test_quiet_hours_defer_21_00_until_next_local_morning(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000041",
            delivery_timezone="Europe/London",
        )

        allowed_at = service.next_allowed_message_time(
            adventure, datetime(2026, 1, 10, 21, 0)
        )

        assert allowed_at == datetime(2026, 1, 11, 8, 0)
        assert service.is_within_quiet_hours(
            adventure, datetime(2026, 1, 10, 21, 0)
        )


def test_quiet_hours_allow_daytime_messages(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000042",
            delivery_timezone="Europe/London",
        )
        daytime = datetime(2026, 1, 10, 15, 0)

        assert service.next_allowed_message_time(adventure, daytime) == daytime
        assert not service.is_within_quiet_hours(adventure, daytime)


def test_scheduler_defers_reminder_during_quiet_hours(
    app, monkeypatch
):
    from app.scheduler.jobs import send_reminders

    app.config["REMINDERS_ENABLED"] = True
    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 1, 10, 22, 0)
            return value.replace(tzinfo=tz) if tz else value

    sent = []
    monkeypatch.setattr(
        "app.services.adventure_service.datetime", FrozenDatetime
    )
    monkeypatch.setattr("app.scheduler.jobs.datetime", FrozenDatetime)
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000043",
            delivery_timezone="Europe/London",
        )
        adventure.next_available_at = datetime(2026, 1, 10, 22, 0)
        db.session.commit()
        sent.clear()

        send_reminders(app)

        db.session.refresh(adventure)
        assert sent == []
        assert adventure.next_available_at == datetime(2026, 1, 11, 8, 0)


def test_reminders_are_disabled_by_default(app, monkeypatch):
    from app.scheduler.jobs import send_reminders

    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        adventure = AdventureService().create_adventure("+15550000045")
        assert adventure.next_available_at is None
        due_at = AdventureService._utc_now()
        adventure.next_available_at = due_at
        db.session.commit()
        sent.clear()

        send_reminders(app)

        db.session.refresh(adventure)
        assert sent == []
        assert adventure.next_available_at == due_at


def complete_episode_one(service, adventure):
    service.process_answer(adventure, "B")
    return adventure


def test_free_player_waits_for_next_delivery_after_episode_one(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000030")

        complete_episode_one(service, adventure)

        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.episode_id == "platform13_split_ep1"
        assert adventure.next_episode_available_at is not None
        assert EpisodeCompletion.query.filter_by(
            adventure_id=adventure.id,
            episode_id="platform13_split_ep1",
        ).one()


def test_standard_player_waits_one_day_after_episode_completion(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000031")
        create_pass(
            adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_schedule"
        )
        db.session.commit()

        complete_episode_one(service, adventure)

        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.next_episode_available_at is not None


def test_standard_release_uses_selected_uk_time(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000035",
            delivery_time="18:00",
        )
        adventure.episode_available_at = datetime(
            2026, 6, 10, 17, 45, tzinfo=timezone.utc
        ).replace(tzinfo=None)

        release = service.next_scheduled_release(adventure)

        assert release == datetime(2026, 6, 11, 17, 0)


def test_standard_release_handles_uk_winter_offset(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000036",
            delivery_time="20:00",
        )
        adventure.episode_available_at = datetime(2026, 12, 10, 19, 0)

        release = service.next_scheduled_release(adventure)

        assert release == datetime(2026, 12, 11, 20, 0)


def test_standard_release_uses_detected_timezone(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000037",
            delivery_time="18:00",
            delivery_timezone="America/New_York",
        )
        adventure.episode_available_at = datetime(2026, 6, 10, 20, 0)

        release = service.next_scheduled_release(adventure)

        assert release == datetime(2026, 6, 11, 22, 0)


def test_purchase_uses_next_day_scheduled_release(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000034")
        purchase = create_pass(
            adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_next"
        )
        db.session.commit()

        assert service.activate_purchase(adventure) == "waiting"
        assert adventure.episode_id == "platform13_split_ep1"
        assert adventure.status == AdventureStatus.WAITING_EPISODE


def test_paid_player_can_start_next_episode_immediately_with_next(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000032")
        purchase = create_pass(
            adventure.phone_number,
            "platform13",
            1,
            PASS_7_EPISODES,
            "cs_next_now",
        )
        db.session.commit()
        complete_episode_one(service, adventure)

        assert service.request_next_episode(adventure) == "started"
        assert adventure.episode_id == "platform13_split_ep2"
        assert adventure.status == AdventureStatus.ACTIVE
        db.session.refresh(purchase)
        assert purchase.remaining == 6


def test_standard_scheduler_releases_due_episode(app, monkeypatch):
    from app.scheduler.jobs import release_due_episodes

    class DaytimeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 1, 10, 12, 0)
            return value.replace(tzinfo=tz) if tz else value

    sent = []
    monkeypatch.setattr(
        "app.services.adventure_service.datetime", DaytimeDatetime
    )
    monkeypatch.setattr("app.scheduler.jobs.datetime", DaytimeDatetime)
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000033")
        purchase = create_pass(
            adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_daily"
        )
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.sms_consent = True
        adventure.next_episode_available_at = service._utc_now()
        db.session.commit()
        sent.clear()

        release_due_episodes(app)

        db.session.refresh(adventure)
        assert adventure.episode_id == "platform13_split_ep2"
        assert adventure.status == AdventureStatus.ACTIVE
        assert sent
        db.session.refresh(purchase)
        assert purchase.remaining == 6


def test_scheduler_sends_renewal_offer_when_pass_is_empty(app, monkeypatch):
    from app.scheduler.jobs import release_due_episodes

    class DaytimeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 1, 10, 12, 0)
            return value.replace(tzinfo=tz) if tz else value

    monkeypatch.setattr("app.scheduler.jobs.datetime", DaytimeDatetime)
    monkeypatch.setattr("app.services.adventure_service.datetime", DaytimeDatetime)
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000045")
        purchase = create_pass(
            adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_empty"
        )
        purchase.remaining = 0
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.sms_consent = True
        adventure.next_episode_available_at = service._utc_now()
        db.session.commit()
        sent.clear()

        release_due_episodes(app)

        db.session.refresh(adventure)
        assert adventure.status == AdventureStatus.PAYWALL
        assert adventure.episode_id == "platform13_split_ep1"
        assert len(sent) == 1
        assert "30 Episode Pass" in sent[0]


def test_scheduler_defers_due_episode_during_quiet_hours(app, monkeypatch):
    from app.scheduler.jobs import release_due_episodes

    class FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            value = cls(2026, 1, 10, 22, 0)
            return value.replace(tzinfo=tz) if tz else value

    sent = []
    monkeypatch.setattr("app.scheduler.jobs.datetime", FrozenDatetime)
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure(
            "+15550000044",
            delivery_timezone="Europe/London",
        )
        create_pass(
            adventure.phone_number, "platform13", 1, PASS_7_EPISODES, "cs_quiet"
        )
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.sms_consent = True
        adventure.next_episode_available_at = datetime(2026, 1, 10, 22, 0)
        db.session.commit()
        sent.clear()

        release_due_episodes(app)

        db.session.refresh(adventure)
        assert sent == []
        assert adventure.episode_id == "platform13_split_ep1"
        assert adventure.status == AdventureStatus.WAITING_EPISODE
        assert adventure.next_episode_available_at == datetime(
            2026, 1, 11, 8, 0
        )
