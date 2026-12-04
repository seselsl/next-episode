import json
import random
from pathlib import Path


class QuestionValidationError(ValueError):
    pass


def is_gsm7_compatible(text):
    return isinstance(text, str) and all(
        character in "\n\r" or 32 <= ord(character) <= 126
        for character in text
    )


class QuestionService:
    def __init__(self, stories_dir=None):
        self.stories_dir = Path(
            stories_dir or Path(__file__).resolve().parents[2] / "stories"
        )

    def load_question(self, question_id):
        bank_file = self._question_bank_file()
        if bank_file is None:
            raise FileNotFoundError("Question bank not found")

        found = next(
            (
                question
                for question in self.list_questions()
                if question["question_id"] == question_id
            ),
            None,
        )
        if found is None:
            raise KeyError(f"Question '{question_id}' not found")
        return found

    def _question_bank_file(self):
        direct = self.stories_dir / "questions.json"
        if direct.is_file():
            return direct
        platform13 = self.stories_dir / "platform13" / "questions.json"
        if platform13.is_file():
            return platform13
        bank_file = next(self.stories_dir.glob("*/questions.json"), None)
        if bank_file is None:
            bank_file = next(self.stories_dir.glob("*/*/questions.json"), None)
        return bank_file

    def list_questions(self):
        bank_file = self._question_bank_file()
        if bank_file is None:
            raise FileNotFoundError("Question bank not found")
        with bank_file.open("r", encoding="utf-8") as handle:
            bank = json.load(handle)
        questions = bank.get("questions") if isinstance(bank, dict) else None
        if not isinstance(questions, list):
            raise QuestionValidationError("Question bank requires a questions list")

        seen_ids = set()
        for question in questions:
            if not isinstance(question, dict):
                raise QuestionValidationError("Each question must be an object")
            current_id = question.get("question_id") or question.get("id")
            if not isinstance(current_id, str) or not current_id:
                raise QuestionValidationError("Each question requires an id")
            question["question_id"] = current_id
            if current_id in seen_ids:
                raise QuestionValidationError(f"Duplicate question_id: {current_id}")
            seen_ids.add(current_id)
            options = question.get("options")
            if not isinstance(options, dict) or not options:
                raise QuestionValidationError(
                    f"Question '{current_id}' requires non-empty options"
                )
            if question.get("type") != "story_choice":
                correct = question.get("correct")
                if not isinstance(correct, str) or correct not in options:
                    raise QuestionValidationError(
                        f"Question '{current_id}' correct answer must match an option key"
                    )
            if not question.get("type"):
                raise QuestionValidationError(f"Question '{current_id}' requires a type")
            if not isinstance(question.get("question"), str):
                raise QuestionValidationError(
                    f"Question '{current_id}' requires question text"
                )
            if not isinstance(question.get("hint"), str) or not question["hint"]:
                raise QuestionValidationError(f"Question '{current_id}' requires a hint")
            text_values = [question["question"], question["hint"], *options.values()]
            if not all(is_gsm7_compatible(value) for value in text_values):
                raise QuestionValidationError(
                    f"Question '{current_id}' contains non-GSM-7 text"
                )
            difficulty = question.get("difficulty")
            if not isinstance(difficulty, int) or difficulty < 1:
                raise QuestionValidationError(
                    f"Question '{current_id}' requires a positive difficulty"
                )
        return questions

    def select_question(self, question_type, difficulty, excluded_ids=()):
        candidates = [
            question
            for question in self.list_questions()
            if question["type"] == question_type
            and question["question_id"] not in set(excluded_ids)
        ]
        if not candidates:
            raise LookupError(f"No unused questions available for '{question_type}'")
        preferred = [
            question
            for question in candidates
            if question.get("difficulty") == difficulty
        ]
        nearest_difficulty = min(
            abs(question.get("difficulty", difficulty) - difficulty)
            for question in candidates
        )
        pool = preferred or [
            question
            for question in candidates
            if abs(question.get("difficulty") - difficulty) == nearest_difficulty
        ]
        return random.choice(pool)

    def validate_answer(self, question_id, answer):
        question = self.load_question(question_id)
        normalized = str(answer).strip().upper()
        valid_answers = {str(key).upper() for key in question["options"]}
        if normalized not in valid_answers:
            return "invalid"
        if question["type"] == "story_choice":
            return "correct"
        correct = question["correct"].strip().upper()
        return "correct" if normalized == correct else "wrong"
