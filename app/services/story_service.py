import json
from pathlib import Path

from app.services.question_service import (
    QuestionService,
    QuestionValidationError,
    is_gsm7_compatible,
)


class StoryValidationError(ValueError):
    pass


class StoryService:
    def __init__(self, stories_dir=None):
        self.stories_dir = Path(stories_dir or Path(__file__).resolve().parents[2] / "stories")
        self.question_service = QuestionService(self.stories_dir)

    def _find_episode_file(self, episode_id):
        episode_file = next(self.stories_dir.glob(f"*/{episode_id}.json"), None)
        if episode_file is None:
            episode_file = next(self.stories_dir.glob(f"*/*/{episode_id}.json"), None)
        if episode_file is None:
            raise FileNotFoundError(f"Episode '{episode_id}' not found")
        return episode_file

    def load_episode(self, episode_id):
        episode_file = self._find_episode_file(episode_id)
        with episode_file.open("r", encoding="utf-8") as handle:
            episode = json.load(handle)
        self._validate_episode(episode, episode_file.parent)
        return episode

    def list_episodes(self):
        episode_files = sorted(self.stories_dir.glob("**/*_ep*.json"))
        return [
            self.load_episode(episode_file.stem)
            for episode_file in episode_files
        ]

    def list_season_episodes(self, world, season):
        return sorted(
            [
                episode
                for episode in self.list_episodes()
                if episode.get("world") == world
                and int(episode.get("season", 0)) == int(season)
            ],
            key=lambda episode: int(episode["episode_id"].rsplit("_ep", 1)[1]),
        )

    def get_next_episode(self, episode_id):
        current = self.load_episode(episode_id)
        episodes = self.list_season_episodes(
            current.get("world"), current.get("season")
        )
        for index, episode in enumerate(episodes):
            if episode["episode_id"] == episode_id:
                return episodes[index + 1] if index + 1 < len(episodes) else None
        raise KeyError(f"Episode '{episode_id}' not found in its season")

    def get_episode_number(self, episode_id):
        episode = self.load_episode(episode_id)
        episodes = self.list_season_episodes(
            episode.get("world"), episode.get("season")
        )
        return next(
            index
            for index, candidate in enumerate(episodes, start=1)
            if candidate["episode_id"] == episode_id
        )

    def question_service_for_episode(self, episode_id):
        return QuestionService(self._find_episode_file(episode_id).parent)

    def _validate_episode(self, episode, episode_dir=None):
        question_service = QuestionService(episode_dir or self.stories_dir)
        if not isinstance(episode, dict):
            raise StoryValidationError("Episode must be a JSON object")
        if not episode.get("episode_id") or not isinstance(episode["episode_id"], str):
            raise StoryValidationError("Episode requires an episode_id")
        scenes = episode.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise StoryValidationError("Episode requires a non-empty scenes list")

        scene_ids = set()
        for scene in scenes:
            if not isinstance(scene, dict) or not scene.get("scene_id"):
                raise StoryValidationError("Each scene requires a scene_id")
            scene_id = scene["scene_id"]
            if scene_id in scene_ids:
                raise StoryValidationError(f"Duplicate scene_id: {scene_id}")
            scene_ids.add(scene_id)
            if not scene.get("message"):
                raise StoryValidationError(f"Scene '{scene_id}' requires a message")
            if not is_gsm7_compatible(scene["message"]):
                raise StoryValidationError(
                    f"Scene '{scene_id}' contains non-GSM-7 text"
                )
            if not scene.get("reveal"):
                question_id = scene.get("question_id")
                question_type = scene.get("question_type")
                if question_id:
                    try:
                        question_service.load_question(question_id)
                    except (FileNotFoundError, KeyError, QuestionValidationError) as exc:
                        raise StoryValidationError(
                            f"Scene '{scene_id}' references invalid question "
                            f"'{question_id}': {exc}"
                        ) from exc
                elif not isinstance(question_type, str) or not question_type:
                    raise StoryValidationError(
                        f"Scene '{scene_id}' requires question_id or question_type"
                    )
                difficulty = scene.get("difficulty")
                if question_type and (
                    not isinstance(difficulty, int) or difficulty < 1
                ):
                    raise StoryValidationError(
                        f"Scene '{scene_id}' requires a positive difficulty"
                    )
            for transition in ("on_success", "on_failure"):
                if (
                    not scene.get("reveal")
                    and (
                        not isinstance(scene.get(transition), str)
                        or not scene[transition]
                    )
                ):
                    raise StoryValidationError(
                        f"Scene '{scene_id}' requires a non-empty {transition}"
                    )
                if scene.get(transition) and not is_gsm7_compatible(
                    scene[transition]
                ):
                    raise StoryValidationError(
                        f"Scene '{scene_id}' {transition} contains non-GSM-7 text"
                    )

    def get_scene(self, episode_id, scene_id):
        episode = self.load_episode(episode_id)
        for scene in episode["scenes"]:
            if scene["scene_id"] == scene_id:
                return scene
        raise KeyError(f"Scene '{scene_id}' not found")

    def get_first_scene(self, episode_id):
        episode = self.load_episode(episode_id)
        return episode["scenes"][0]

    def get_next_scene(self, episode_id, current_scene_id):
        episode = self.load_episode(episode_id)
        for index, scene in enumerate(episode["scenes"]):
            if scene["scene_id"] == current_scene_id:
                if index + 1 == len(episode["scenes"]):
                    return None
                return episode["scenes"][index + 1]
        raise KeyError(f"Scene '{current_scene_id}' not found")
