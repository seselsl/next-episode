import pytest

from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService


def test_correct_answer(app):
    with app.app_context():
        adventure = AdventureService().create_adventure("+15550000001")
        result = AdventureService().validate_answer(adventure, "A")
        assert result == "correct"


def test_wrong_answer_applies_penalty(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000002")
        result = service.validate_answer(adventure, "C")
        assert result == "wrong"
        service.apply_penalty(adventure, "Wait 10 minutes")
        assert adventure.status == AdventureStatus.PENALTY
        assert adventure.mistakes == 1
        assert adventure.next_available_at is not None


def test_invalid_answer(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000003")
        assert service.validate_answer(adventure, "Z") == "invalid"


def test_multiple_mistakes(app):
    with app.app_context():
        service = AdventureService()
        adventure = service.create_adventure("+15550000004")
        service.apply_penalty(adventure, "Wait 10 minutes")
        first_delay = adventure.next_available_at
        service.apply_penalty(adventure, "Wait 10 minutes")
        assert adventure.mistakes == 2
        assert adventure.next_available_at > first_delay
