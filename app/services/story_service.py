import json
from pathlib import Path


class StoryValidationError(ValueError):
    pass


class StoryService:
    def __init__(self, stories_dir=None):
        self.stories_dir = Path(stories_dir or Path(__file__).resolve().parents[2] / "stories")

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
            if "question" not in scene:
                raise StoryValidationError(f"Scene '{scene_id}' requires a question")

        for scene in scenes:
            next_scene = scene.get("next_scene")
            if next_scene is not None and next_scene not in scene_ids:
                raise StoryValidationError(
                    f"Scene '{scene['scene_id']}' references missing scene '{next_scene}'"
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
                next_scene_id = scene.get("next_scene")
                if not next_scene_id:
                    return None
                return self.get_scene(episode_id, next_scene_id)
        raise KeyError(f"Scene '{current_scene_id}' not found")
