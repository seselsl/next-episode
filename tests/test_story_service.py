import json
from pathlib import Path

import pytest

from app.services.question_service import QuestionService
from app.services.story_service import StoryService, StoryValidationError


def test_load_episode():
    episode = StoryService().load_episode("platform13_ep1")
    assert episode["episode_id"] == "platform13_ep1"
    assert len(episode["scenes"]) == 5
    assert episode["scenes"][0]["question_id"] == "P13-E1-Q1"
    assert QuestionService().validate_answer("P13-E1-Q1", "A") == "correct"
    assert QuestionService().validate_answer("P13-E1-Q2", "C") == "correct"
    assert QuestionService().validate_answer("P13-E1-Q3", "B") == "correct"
    assert QuestionService().validate_answer("P13-E1-Q4", "B") == "correct"
    assert QuestionService().validate_answer("P13-E1-Q5", "NEXT") == "correct"


def test_missing_transition_message(tmp_path):
    stories = tmp_path / "platform13"
    stories.mkdir()
    (stories / "platform13_ep1.json").write_text(
        json.dumps({
            "episode_id": "platform13_ep1",
            "title": "Test",
            "scenes": [{
                "scene_id": "S1",
                "message": "Message",
                "question_id": "test-q",
                "on_failure": "Try again",
            }],
        }),
        encoding="utf-8",
    )
    (stories / "questions.json").write_text(
        json.dumps({
            "questions": [{
                "question_id": "test-q",
                "type": "multiple_choice",
                "options": {"A": "yes"},
                "correct": "A",
            }]
        }),
        encoding="utf-8",
    )
    with pytest.raises(StoryValidationError):
        StoryService(tmp_path).load_episode("platform13_ep1")


def test_get_next_scene_uses_episode_order():
    service = StoryService()
    assert service.get_next_scene("platform13_ep1", "P13-E1-S1")["scene_id"] == "P13-E1-S2"
    assert service.get_next_scene("platform13_ep1", "P13-E1-S5") is None


def test_load_episode_two_with_current_scene_schema():
    episode = StoryService().load_episode("platform13_ep2")
    assert episode["scenes"][0]["on_success"]
    assert episode["scenes"][0]["on_failure"]


@pytest.mark.parametrize("episode_id", ["platform13_ep1", "platform13_ep2", "platform13_ep3"])
def test_episodes_reference_questions_and_use_transition_schema(episode_id):
    episode = StoryService().load_episode(episode_id)
    assert all("question_id" in scene for scene in episode["scenes"])
    assert all("on_success" in scene and "on_failure" in scene for scene in episode["scenes"])


def test_missing_episode():
    with pytest.raises(FileNotFoundError):
        StoryService().load_episode("does_not_exist")


def test_invalid_episode_structure(tmp_path):
    stories = tmp_path / "test"
    stories.mkdir()
    (stories / "bad_ep.json").write_text(json.dumps({"episode_id": "bad_ep"}), encoding="utf-8")
    with pytest.raises(StoryValidationError):
        StoryService(tmp_path).load_episode("bad_ep")
