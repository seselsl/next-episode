from datetime import timedelta

import pytest

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, QuestionUsage
from app.services.adventure_service import AdventureService, REMINDER_MINUTES


def choose_wrong(question):
    return next(key for key in question["options"] if key != question["correct"])


def test_story_choice_accepts_any_valid_answer(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000001")

        result = service.process_answer(adventure, "C")

        assert result == "correct"
        assert adventure.current_scene_id == "P13-E1-S2"


def test_first_wrong_answer_sends_hint_and_allows_immediate_retry(app, monkeypatch):
    sent = []
    monkeypatch.setattr(
        "app.services.sms_service.SmsService.send_sms",
        lambda self, phone_number, body: sent.append(body),
    )
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000002")
        service.process_answer(adventure, "A")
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
        service.process_answer(adventure, "A")
        question = service.load_current_question(adventure)
        service.process_answer(adventure, choose_wrong(question))
        sent.clear()

        result = service.process_answer(adventure, choose_wrong(question))

        assert result == "continued"
        assert adventure.status == AdventureStatus.PAYWALL
        assert adventure.current_scene_id == "P13-E1-S2"
        assert "Correct answer:" in sent[-1]


def test_trial_paywall_after_two_scenes(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000005")
        assert service.process_answer(adventure, "A") == "correct"
        question = service.load_current_question(adventure)

        assert service.process_answer(adventure, question["correct"]) == "correct"
        assert adventure.status == AdventureStatus.PAYWALL
        assert adventure.current_scene_id == "P13-E1-S2"


def test_question_reminder_deadline_is_ten_minutes(app):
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
        service.process_answer(episode_one, "A")
        first_dynamic_id = episode_one.current_question_id
        episode_one.status = AdventureStatus.COMPLETED
        db.session.commit()

        episode_two = service.create_adventure(
            "+15550000008", "platform13_ep2"
        )
        service.process_answer(episode_two, "A")

        assert episode_two.current_question_id != first_dynamic_id
        usage = QuestionUsage.query.filter_by(
            phone_number="+15550000008"
        ).all()
        assert first_dynamic_id in [item.question_id for item in usage]


def test_invalid_answer_does_not_change_attempts(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000003")
        assert service.process_answer(adventure, "Z") == "invalid"
        assert adventure.question_attempts == 0


def test_scheduler_sends_question_only_without_story_or_hint(app, monkeypatch):
    from app.scheduler.jobs import send_reminders

    sent = []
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
        assert question["question"] in sent[0]
        assert "Hint:" not in sent[0]
        assert scene["message"] not in sent[0]
        assert adventure.next_available_at is None


def test_scheduler_reschedules_reminder_when_sms_fails(app, monkeypatch):
    from app.scheduler.jobs import send_reminders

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
