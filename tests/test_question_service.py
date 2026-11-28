import json

import pytest

from app.services.question_service import QuestionService, QuestionValidationError


def test_load_question_and_validate_answer():
    service = QuestionService()
    question = service.load_question("P13-E1-Q1")

    assert question["correct"] == "A"
    assert service.validate_answer("P13-E1-Q1", " a ") == "correct"
    assert service.validate_answer("P13-E1-Q1", "B") == "wrong"
    assert service.validate_answer("P13-E1-Q1", "Z") == "invalid"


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
