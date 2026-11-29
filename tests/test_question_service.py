import json

import pytest

from app.services.question_service import QuestionService, QuestionValidationError


def test_load_question_and_validate_answer():
    service = QuestionService()
    question = service.load_question("MP_SEQ_001")

    assert question["correct"] == "B"
    assert question["hint"]
    assert service.validate_answer("MP_SEQ_001", " b ") == "correct"
    assert service.validate_answer("MP_SEQ_001", "A") == "wrong"
    assert service.validate_answer("MP_SEQ_001", "Z") == "invalid"


def test_story_choice_accepts_every_valid_path():
    service = QuestionService()
    assert service.validate_answer("P13-E1-CHOICE", "A") == "correct"
    assert service.validate_answer("P13-E1-CHOICE", "B") == "correct"
    assert service.validate_answer("P13-E1-CHOICE", "C") == "correct"


def test_select_question_prefers_requested_difficulty(monkeypatch):
    monkeypatch.setattr(
        "app.services.question_service.random.choice",
        lambda candidates: candidates[0],
    )
    question = QuestionService().select_question("mensa_pattern", 3)

    assert question["type"] == "mensa_pattern"
    assert question["difficulty"] == 3


def test_missing_question_id_raises():
    with pytest.raises(KeyError, match="not found"):
        QuestionService().load_question("missing-question")


def test_invalid_question_bank_is_rejected(tmp_path):
    stories = tmp_path / "platform13"
    stories.mkdir()
    (stories / "questions.json").write_text(
        json.dumps({"questions": [{"question_id": "broken", "options": {}, "correct": "A"}]}),
        encoding="utf-8",
    )

    with pytest.raises(QuestionValidationError, match="non-empty options"):
        QuestionService(tmp_path).load_question("broken")


def test_question_bank_requires_gsm7_text(tmp_path):
    stories = tmp_path / "platform13"
    stories.mkdir()
    (stories / "questions.json").write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "question_id": "broken",
                        "type": "logic",
                        "difficulty": 1,
                        "question": "Choose 🚂",
                        "options": {"A": "Yes"},
                        "correct": "A",
                        "hint": "Look again.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(QuestionValidationError, match="non-GSM-7"):
        QuestionService(tmp_path).load_question("broken")
