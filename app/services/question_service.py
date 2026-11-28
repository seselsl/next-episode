import json
from pathlib import Path


class QuestionValidationError(ValueError):
    pass


class QuestionService:
    def __init__(self, stories_dir=None):
        self.stories_dir = Path(
            stories_dir or Path(__file__).resolve().parents[2] / "stories"
        )

    def load_question(self, question_id):
        bank_file = next(self.stories_dir.glob("*/questions.json"), None)
        if bank_file is None:
            bank_file = next(self.stories_dir.glob("*/*/questions.json"), None)
        if bank_file is None:
            raise FileNotFoundError("Question bank not found")

        with bank_file.open("r", encoding="utf-8") as handle:
            bank = json.load(handle)
        questions = bank.get("questions") if isinstance(bank, dict) else None
        if not isinstance(questions, list):
            raise QuestionValidationError("Question bank requires a questions list")

        found = None
        seen_ids = set()
        for question in questions:
            if not isinstance(question, dict):
                raise QuestionValidationError("Each question must be an object")
            current_id = question.get("question_id")
            if not isinstance(current_id, str) or not current_id:
                raise QuestionValidationError("Each question requires a question_id")
            if current_id in seen_ids:
                raise QuestionValidationError(f"Duplicate question_id: {current_id}")
            seen_ids.add(current_id)

            options = question.get("options")
            correct = question.get("correct")
            if not isinstance(options, dict) or not options:
                raise QuestionValidationError(
                    f"Question '{current_id}' requires non-empty options"
                )
            if not isinstance(correct, str) or correct not in options:
                raise QuestionValidationError(
                    f"Question '{current_id}' correct answer must match an option key"
                )
            if not question.get("type"):
                raise QuestionValidationError(f"Question '{current_id}' requires a type")
            if current_id == question_id:
                found = question

        if found is None:
            raise KeyError(f"Question '{question_id}' not found")
        return found

    def validate_answer(self, question_id, answer):
        question = self.load_question(question_id)
        normalized = str(answer).strip().upper()
        valid_answers = {str(key).upper() for key in question["options"]}
        if normalized not in valid_answers:
            return "invalid"
        correct = question["correct"].strip().upper()
        return "correct" if normalized == correct else "wrong"
