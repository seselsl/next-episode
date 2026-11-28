import pytest

from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService


def test_correct_answer(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000001")
        result = service.process_answer(adventure, "A")
        assert result == "correct"
        assert adventure.current_scene_id == "P13-E1-S2"


def test_wrong_answer_applies_penalty(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000002")
        result = service.process_answer(adventure, "C")
        assert result == "wrong"
        assert adventure.status == AdventureStatus.PENALTY
        assert adventure.mistakes == 1
        assert adventure.next_available_at is not None


def test_invalid_answer(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000003")
        assert service.process_answer(adventure, "Z") == "invalid"


def test_trial_paywall_after_two_scenes(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000005")
        assert service.process_answer(adventure, "A") == "correct"
        assert adventure.current_scene_id == "P13-E1-S2"

        assert service.process_answer(adventure, "C") == "correct"
        assert adventure.status == AdventureStatus.PAYWALL
        assert adventure.current_scene_id == "P13-E1-S2"


def test_multiple_mistakes(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000004")
        service.apply_penalty(adventure, "Wait 10 minutes")
        first_delay = adventure.next_available_at
        service.apply_penalty(adventure, "Wait 10 minutes")
        assert adventure.mistakes == 2
        assert adventure.next_available_at > first_delay
