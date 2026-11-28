import json
from pathlib import Path

from app.services.question_service import QuestionService, QuestionValidationError


class StoryValidationError(ValueError):
    pass


class StoryService:
    def __init__(self, stories_dir=None):
        self.stories_dir = Path(stories_dir or Path(__file__).resolve().parents[2] / "stories")
        self.question_service = QuestionService(self.stories_dir)

    def load_episode(self, episode_id):
        episode_file = next(self.stories_dir.glob(f"*/{episode_id}.json"), None)
        if episode_file is None:
            episode_file = next(self.stories_dir.glob(f"*/*/{episode_id}.json"), None)
        if episode_file is None:
            raise FileNotFoundError(f"Episode '{episode_id}' not found")

        with episode_file.open("r", encoding="utf-8") as handle:
            episode = json.load(handle)
        self._validate_episode(episode)
        return episode

    def list_episodes(self):
        episode_files = sorted(self.stories_dir.glob("**/*_ep*.json"))
        return [
            self.load_episode(episode_file.stem)
            for episode_file in episode_files
        ]

    def _validate_episode(self, episode):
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
            question_id = scene.get("question_id")
            if not isinstance(question_id, str) or not question_id:
                raise StoryValidationError(f"Scene '{scene_id}' requires a question_id")
            try:
                self.question_service.load_question(question_id)
            except (FileNotFoundError, KeyError, QuestionValidationError) as exc:
                raise StoryValidationError(
                    f"Scene '{scene_id}' references invalid question '{question_id}'"
                ) from exc
            for transition in ("on_success", "on_failure"):
                if not isinstance(scene.get(transition), str) or not scene[transition]:
                    raise StoryValidationError(
                        f"Scene '{scene_id}' requires a non-empty {transition}"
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
