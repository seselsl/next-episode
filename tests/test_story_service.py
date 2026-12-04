import json

import pytest

from app.services.story_service import StoryService, StoryValidationError


def test_load_episode():
    episode = StoryService().load_episode("platform13_ep1")
    assert episode["episode_id"] == "platform13_ep1"
    assert len(episode["scenes"]) == 6
    assert episode["scenes"][0]["question_id"] == "P13-E1-CHOICE"
    assert episode["scenes"][-1]["reveal"] is True


def test_split_platform13_sequence_preserves_scenes_and_excludes_backup():
    service = StoryService()
    originals = [
        service.load_episode("platform13_ep1"),
        service.load_episode("platform13_ep2"),
        service.load_episode("platform13_ep3"),
        service.load_episode("platform13_ep4"),
        service.load_episode("platform13_ep5"),
    ]
    episodes = service.list_season_episodes("platform13", 1)
    assert [episode["episode_id"] for episode in episodes] == [
        f"platform13_split_ep{number}" for number in range(1, 31)
    ]
    assert [episode["scenes"][0]["scene_id"] for episode in episodes] == [
        scene["scene_id"] for original in originals for scene in original["scenes"]
    ]
    assert all(len(episode["scenes"]) == 1 for episode in episodes)
    for index, original in enumerate(originals[1:], start=1):
        for split, source in zip(
            episodes[index * 6 : (index + 1) * 6], original["scenes"]
        ):
            scene = split["scenes"][0]
            assert scene.get("question_id") == source.get("question_id")
            assert scene.get("reveal") == source.get("reveal")
            if not source.get("reveal"):
                assert scene["message"] == source["message"]
                assert scene["on_failure"] == source["on_failure"]
                assert scene["on_success"].startswith(source["on_success"])
            else:
                ending = f"END OF EPISODE {index + 1}"
                if ending in source["message"]:
                    assert scene["message"].startswith(source["message"].split(ending)[0])
                    assert f"END OF EPISODE {(index + 1) * 6}" in scene["message"]
                else:
                    assert scene["message"].startswith(source["message"])
    for current, following in zip(episodes, episodes[1:]):
        assert service.get_next_episode(current["episode_id"]) == following
    assert service.get_next_episode(episodes[-1]["episode_id"])["episode_id"] == (
        "platform13_split_ep31"
    )
    assert service.get_next_episode("platform13_ep1")["episode_id"] == "platform13_ep2"
    assert service.question_service_for_episode("platform13_ep2").load_question(
        service.load_episode("platform13_ep2")["scenes"][0]["question_id"]
    )


def test_split_episode_four_preserves_scenes_and_questions():
    service = StoryService()
    original = service.load_episode("platform13_ep4")
    for number, source in enumerate(original["scenes"], start=19):
        episode = service.load_episode(f"platform13_split_ep{number}")
        assert len(episode["scenes"]) == 1
        scene = episode["scenes"][0]
        assert scene["scene_id"] == source["scene_id"]
        assert scene.get("question_id") == source.get("question_id")
        assert scene.get("reveal") == source.get("reveal")
        if source.get("reveal"):
            assert scene["message"].startswith(source["message"].replace(
                "END OF EPISODE 4", "END OF EPISODE 24"
            ))
        else:
            assert scene["message"] == source["message"]
            assert scene["on_failure"] == source["on_failure"]
            assert scene["on_success"].startswith(source["on_success"])
            assert "Reply NEXT" in scene["on_success"]


def test_split_episode_five_preserves_scenes_and_questions():
    service = StoryService()
    original = service.load_episode("platform13_ep5")
    for number, source in enumerate(original["scenes"], start=25):
        episode = service.load_episode(f"platform13_split_ep{number}")
        assert len(episode["scenes"]) == 1
        scene = episode["scenes"][0]
        assert scene["scene_id"] == source["scene_id"]
        if source.get("reveal"):
            assert scene["message"].startswith(source["message"])
        else:
            assert scene["message"] == source["message"]
        assert scene.get("question_id") == source.get("question_id")
        assert scene.get("reveal") == source.get("reveal")
        if not source.get("reveal"):
            assert scene["on_failure"] == source["on_failure"]
            assert scene["on_success"].startswith(source["on_success"])
            assert "Reply NEXT" in scene["on_success"]


def test_split_episode_six_is_ordered_in_season_two():
    service = StoryService()
    original = service.load_episode("platform13_ep6")
    episodes = service.list_season_episodes("platform13", 2)
    assert [episode["episode_id"] for episode in episodes] == [
        f"platform13_split_ep{number}" for number in range(31, 43)
    ]
    assert service.get_next_episode("platform13_split_ep30") == episodes[0]
    for split, source in zip(episodes[:6], original["scenes"]):
        assert len(split["scenes"]) == 1
        scene = split["scenes"][0]
        assert scene["scene_id"] == source["scene_id"]
        assert scene.get("question_id") == source.get("question_id")
        assert scene.get("reveal") == source.get("reveal")
        if source.get("reveal"):
            assert scene["message"].startswith(source["message"].replace(
                "END OF EPISODE 1", "END OF EPISODE 36"
            ))
        else:
            assert scene["message"] == source["message"]
            assert scene["on_failure"] == source["on_failure"]
            assert scene["on_success"].startswith(source["on_success"])
            assert "Reply NEXT" in scene["on_success"]
    for current, following in zip(episodes, episodes[1:]):
        assert service.get_next_episode(current["episode_id"]) == following
    assert service.get_next_episode(episodes[-1]["episode_id"]) is None


def test_split_episode_seven_preserves_scenes_and_questions():
    service = StoryService()
    original = service.load_episode("platform13_ep7")
    for number, source in enumerate(original["scenes"], start=37):
        episode = service.load_episode(f"platform13_split_ep{number}")
        assert episode["season"] == 2
        assert len(episode["scenes"]) == 1
        scene = episode["scenes"][0]
        assert scene["scene_id"] == source["scene_id"]
        assert scene.get("question_id") == source.get("question_id")
        assert scene.get("reveal") == source.get("reveal")
        if source.get("reveal"):
            assert scene["message"] == source["message"].replace(
                "END OF EPISODE 2", "END OF EPISODE 42"
            )
        else:
            assert scene["message"] == source["message"]
            assert scene["on_failure"] == source["on_failure"]
            assert scene["on_success"].startswith(source["on_success"])
            assert "Reply NEXT" in scene["on_success"]


@pytest.mark.parametrize("marker", ["", None, 42, "not present", "The"])
def test_invalid_sms_split_marker_is_rejected(marker):
    service = StoryService()
    episode = service.load_episode("platform13_split_ep30")
    episode["scenes"][0]["sms_split_before"] = marker
    with pytest.raises(StoryValidationError):
        service._validate_episode(episode)


def test_sms_split_rejects_oversized_part_and_question_scene():
    service = StoryService()
    episode = service.load_episode("platform13_split_ep30")
    episode["scenes"][0]["sms_split_before"] = "The station falls silent."
    with pytest.raises(StoryValidationError):
        service._validate_episode(episode)
    episode = service.load_episode("platform13_split_ep29")
    episode["scenes"][0]["sms_split_before"] = "announces"
    with pytest.raises(StoryValidationError):
        service._validate_episode(episode)


@pytest.mark.parametrize("message", ["", None, 42, "not GSM-7 \u2014"])
def test_awaiting_continuation_message_must_be_valid(message):
    service = StoryService()
    episode = service.load_episode("platform13_split_ep6")
    episode["awaiting_continuation_message"] = message
    with pytest.raises(StoryValidationError):
        service._validate_episode(episode)


def test_missing_transition_message(tmp_path):
    stories = tmp_path / "platform13"
    stories.mkdir()
    (stories / "platform13_ep1.json").write_text(
        json.dumps(
            {
                "episode_id": "platform13_ep1",
                "title": "Test",
                "scenes": [
                    {
                        "scene_id": "S1",
                        "message": "Message",
                        "question_id": "test-q",
                        "on_failure": "Try again",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (stories / "questions.json").write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "question_id": "test-q",
                        "type": "multiple_choice",
                        "difficulty": 1,
                        "question": "Choose one",
                        "options": {"A": "yes"},
                        "correct": "A",
                        "hint": "It is yes.",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(StoryValidationError):
        StoryService(tmp_path).load_episode("platform13_ep1")


def test_get_next_scene_uses_episode_order():
    service = StoryService()
    assert (
        service.get_next_scene("platform13_ep1", "P13-E1-S1")["scene_id"]
        == "P13-E1-S2"
    )
    assert service.get_next_scene("platform13_ep1", "P13-E1-S6") is None


@pytest.mark.parametrize(
    "episode_id",
    [
        "platform13_ep1",
        "platform13_ep2",
        "platform13_ep3",
        "platform13_ep4",
        "platform13_ep5",
    ],
)
def test_episodes_have_planned_six_scene_structure(episode_id):
    episode = StoryService().load_episode(episode_id)
    scenes = episode["scenes"]
    assert len(scenes) == 6
    expected_types = [
        "story_choice",
        "mensa_pattern",
        "advanced_math",
        "logic",
        "vocabulary",
    ]
    for scene, expected_type in zip(scenes[:5], expected_types):
        question = StoryService().question_service_for_episode(
            episode_id
        ).load_question(scene["question_id"])
        assert question["type"] == expected_type
    assert scenes[5]["reveal"] is True


def test_missing_episode():
    with pytest.raises(FileNotFoundError):
        StoryService().load_episode("does_not_exist")


def test_invalid_episode_structure(tmp_path):
    stories = tmp_path / "test"
    stories.mkdir()
    (stories / "bad_ep.json").write_text(
        json.dumps({"episode_id": "bad_ep"}), encoding="utf-8"
    )
    with pytest.raises(StoryValidationError):
        StoryService(tmp_path).load_episode("bad_ep")


def test_episode_rejects_non_gsm7_text(tmp_path):
    stories = tmp_path / "platform13"
    stories.mkdir()
    (stories / "platform13_ep1.json").write_text(
        json.dumps(
            {
                "episode_id": "platform13_ep1",
                "title": "Bad text",
                "scenes": [
                    {
                        "scene_id": "S1",
                        "message": "Welcome 🚂",
                        "reveal": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    with pytest.raises(StoryValidationError, match="non-GSM-7"):
        StoryService(tmp_path).load_episode("platform13_ep1")


def test_episode_uses_question_bank_from_its_story_world(tmp_path):
    world = tmp_path / "another_world"
    world.mkdir()
    question = {
        "question_id": "WORLD-CHOICE",
        "type": "story_choice",
        "difficulty": 1,
        "question": "Which path?",
        "options": {"A": "North"},
        "hint": "Every path converges.",
    }
    (world / "questions.json").write_text(
        json.dumps({"questions": [question]}), encoding="utf-8"
    )
    (world / "world_s2_ep1.json").write_text(
        json.dumps(
            {
                "episode_id": "world_s2_ep1",
                "title": "Another World",
                "scenes": [
                    {
                        "scene_id": "W-S1",
                        "message": "Begin.",
                        "question_id": "WORLD-CHOICE",
                        "on_success": "Continue.",
                        "on_failure": "Continue.",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    service = StoryService(tmp_path)
    service.load_episode("world_s2_ep1")

    assert service.question_service_for_episode(
        "world_s2_ep1"
    ).load_question("WORLD-CHOICE") == question


def test_platform13_episodes_do_not_reuse_puzzle_questions():
    service = StoryService()
    usages = {}
    for episode in service.list_episodes():
        for scene in episode["scenes"][1:5]:
            question_id = scene["question_id"]
            usages.setdefault(question_id, []).append(scene["scene_id"])

    duplicates = {
        question_id: scenes
        for question_id, scenes in usages.items()
        if len(scenes) > 1
    }
    assert duplicates == {}


def test_christmas_winter_wonderland_has_two_complete_seasons():
    service = StoryService()

    season_one = service.list_season_episodes(
        "christmas_winter_wonderland", 1
    )
    season_two = service.list_season_episodes(
        "christmas_winter_wonderland", 2
    )

    assert len(season_one) == 7
    assert len(season_two) == 7
    assert all(len(episode["scenes"]) == 6 for episode in season_one + season_two)
    assert all(
        episode["scenes"][-1].get("reveal")
        for episode in season_one + season_two
    )


def test_christmas_world_uses_unique_question_ids():
    service = StoryService()
    episodes = service.list_season_episodes(
        "christmas_winter_wonderland", 1
    ) + service.list_season_episodes("christmas_winter_wonderland", 2)
    question_ids = [
        scene["question_id"]
        for episode in episodes
        for scene in episode["scenes"]
        if scene.get("question_id")
    ]

    assert len(question_ids) == 70
    assert len(question_ids) == len(set(question_ids))


def test_episode_six_uses_distinct_questions():
    service = StoryService()
    episode = service.load_episode("platform13_ep6")
    question_ids = [
        scene["question_id"]
        for scene in episode["scenes"]
        if not scene.get("reveal")
    ]

    assert question_ids == [
        "P13-S2-E1-CHOICE",
        "MP_MEMORY_001",
        "MATH_ARCHIVE_001",
        "LOGIC_CARRIAGE_001",
        "VOCAB_ERASED_001",
    ]
    assert len(question_ids) == len(set(question_ids))
    assert all(
        service.question_service_for_episode("platform13_ep6").load_question(
            question_id
        )
        for question_id in question_ids
    )


def test_episode_seven_uses_distinct_questions():
    service = StoryService()
    episode = service.load_episode("platform13_ep7")
    question_ids = [
        scene["question_id"]
        for scene in episode["scenes"]
        if not scene.get("reveal")
    ]

    assert question_ids == [
        "P13-S2-E2-CHOICE",
        "MP_CARRIAGE_001",
        "MATH_LUGGAGE_001",
        "LOGIC_RECORD_001",
        "VOCAB_FRAGILE_001",
    ]
    assert len(question_ids) == len(set(question_ids))
    assert all(
        service.question_service_for_episode("platform13_ep7").load_question(
            question_id
        )
        for question_id in question_ids
    )
