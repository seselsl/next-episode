import json
from pathlib import Path

from app.services.question_service import (
    QuestionService,
    QuestionValidationError,
    is_gsm7_compatible,
)
from app.services.sms_service import SmsService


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

    def find_live_episode_file(self, episode_id):
        """Return the episode file, ignoring backup folders."""
        for pattern in (f"*/{episode_id}.json", f"*/*/{episode_id}.json"):
            for path in sorted(self.stories_dir.glob(pattern)):
                relative = path.relative_to(self.stories_dir)
                if not any(part.lower() in {"backup", "bakcup"} for part in relative.parts):
                    return path
        raise FileNotFoundError(f"Episode '{episode_id}' not found")

    def load_episode(self, episode_id):
        episode_file = self._find_episode_file(episode_id)
        with episode_file.open("r", encoding="utf-8") as handle:
            episode = json.load(handle)
        self._validate_episode(episode, self._question_directory(episode_file))
        return episode

    def list_episodes(self):
        episode_files = sorted(
            path for path in self.stories_dir.glob("**/*_ep*.json")
            if not any(part.lower() in {"backup", "bakcup"} for part in path.parts)
        )
        return [
            episode
            for episode_file in episode_files
            for episode in [self.load_episode(episode_file.stem)]
            if not episode.get("catalog_hidden")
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
        episodes = self._sequence_episodes(current)
        for index, episode in enumerate(episodes):
            if episode["episode_id"] == episode_id:
                if index + 1 < len(episodes):
                    if current.get("next_episode_id"):
                        raise StoryValidationError(
                            f"Episode '{episode_id}' is not the last episode of its season"
                        )
                    return episodes[index + 1]
                next_id = current.get("next_episode_id")
                if next_id is None:
                    return None
                following = self.load_episode(next_id)
                if (
                    following.get("world") != current.get("world")
                    or int(following.get("season", 0)) <= int(current.get("season", 0))
                ):
                    raise StoryValidationError(
                        f"Episode '{episode_id}' must continue in a later season of the same world"
                    )
                following_season = self._sequence_episodes(following)
                if not following_season or following_season[0]["episode_id"] != next_id:
                    raise StoryValidationError(
                        f"Episode '{episode_id}' must continue at the start of the next season"
                    )
                return following
        raise KeyError(f"Episode '{episode_id}' not found in its season")

    def get_episode_number(self, episode_id):
        episode = self.load_episode(episode_id)
        episodes = self._sequence_episodes(episode)
        return next(
            index
            for index, candidate in enumerate(episodes, start=1)
            if candidate["episode_id"] == episode_id
        )

    def question_service_for_episode(self, episode_id):
        return QuestionService(
            self._question_directory(self._find_episode_file(episode_id))
        )

    @staticmethod
    def _question_directory(episode_file):
        directory = episode_file.parent
        if not (directory / "questions.json").is_file() and (
            directory.parent / "questions.json"
        ).is_file():
            return directory.parent
        return directory

    def _sequence_episodes(self, episode):
        if episode["episode_id"].startswith("platform13_ep"):
            directory = self.stories_dir / "platform13"
            files = list(directory.glob("platform13_ep*.json"))
            files.extend((directory / "bakcup").glob("platform13_ep*.json"))
            episodes = [self.load_episode(path.stem) for path in files]
            return sorted(
                [
                    item for item in episodes
                    if item.get("world") == episode.get("world")
                    and int(item.get("season", 0)) == int(episode.get("season", 0))
                ],
                key=lambda item: int(item["episode_id"].rsplit("_ep", 1)[1]),
            )
        return self.list_season_episodes(episode.get("world"), episode.get("season"))

    def _validate_episode(self, episode, episode_dir=None):
        question_service = QuestionService(episode_dir or self.stories_dir)
        if not isinstance(episode, dict):
            raise StoryValidationError("Episode must be a JSON object")
        if not episode.get("episode_id") or not isinstance(episode["episode_id"], str):
            raise StoryValidationError("Episode requires an episode_id")
        if "next_episode_id" in episode and (
            not isinstance(episode["next_episode_id"], str)
            or not episode["next_episode_id"]
        ):
            raise StoryValidationError("Episode requires a valid next_episode_id")
        scenes = episode.get("scenes")
        if not isinstance(scenes, list) or not scenes:
            raise StoryValidationError("Episode requires a non-empty scenes list")
        if "awaiting_continuation_message" in episode and (
            not episode["awaiting_continuation_message"]
            or not is_gsm7_compatible(episode["awaiting_continuation_message"])
        ):
            raise StoryValidationError("Episode requires a valid awaiting continuation message")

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
            if "sms_split_before" in scene:
                marker = scene["sms_split_before"]
                if (
                    not scene.get("reveal")
                    or len(scenes) != 1
                    or not isinstance(marker, str)
                    or not marker
                    or scene["message"].count(marker) != 1
                ):
                    raise StoryValidationError(
                        f"Scene '{scene_id}' requires a unique SMS split marker "
                        "on a single-scene reveal"
                    )
                try:
                    SmsService.format_scene_messages(scene)
                except ValueError as exc:
                    raise StoryValidationError(
                        f"Scene '{scene_id}' has invalid SMS parts: {exc}"
                    ) from exc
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
            if "on_wrong_complete" in scene:
                if (
                    scene.get("reveal")
                    or scene is not scenes[-1]
                    or not scene["on_wrong_complete"]
                    or not is_gsm7_compatible(scene["on_wrong_complete"])
                ):
                    raise StoryValidationError(
                        f"Scene '{scene_id}' requires a valid on_wrong_complete "
                        "message on the final question scene"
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
