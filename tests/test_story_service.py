import json
from pathlib import Path

import pytest

from app.services.story_service import StoryService, StoryValidationError


def test_load_episode():
    episode = StoryService().load_episode("platform13_ep1")
    assert episode["episode_id"] == "platform13_ep1"
    assert len(episode["scenes"]) == 5
    assert episode["scenes"][0]["question"]["correct"] == "A"
    assert episode["scenes"][1]["question"]["correct"] == "B"
    assert episode["scenes"][2]["question"]["correct"] == "B"
    assert episode["scenes"][3]["question"]["correct"] == "B"
    assert episode["scenes"][4]["question"]["correct"] == "NEXT"


def test_missing_scene(tmp_path):
    stories = tmp_path / "platform13"
    stories.mkdir()
    (stories / "platform13_ep1.json").write_text(
        json.dumps({
            "episode_id": "platform13_ep1",
            "title": "Test",
            "scenes": [{
                "scene_id": "S1",
                "message": "Message",
                "question": {"type": "multiple_choice", "options": {"A": "yes"}, "correct": "A"},
                "next_scene": "missing",
            }],
        }),
        encoding="utf-8",
    )
    with pytest.raises(StoryValidationError):
        StoryService(tmp_path).load_episode("platform13_ep1")


def test_missing_episode():
    with pytest.raises(FileNotFoundError):
        StoryService().load_episode("does_not_exist")


def test_invalid_episode_structure(tmp_path):
    stories = tmp_path / "test"
    stories.mkdir()
    (stories / "bad_ep.json").write_text(json.dumps({"episode_id": "bad_ep"}), encoding="utf-8")
    with pytest.raises(StoryValidationError):
        StoryService(tmp_path).load_episode("bad_ep")
