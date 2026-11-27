from datetime import datetime, timedelta, timezone

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus
from app.services.story_service import StoryService
from app.services.sms_service import SmsService


PENALTY_MINUTES = 10


class AdventureService:
    def __init__(self):
        self.story_service = StoryService()
        self.sms_service = SmsService()

    def create_adventure(self, phone_number, episode_id="platform13_ep1"):
        episode = self.story_service.load_episode(episode_id)
        active = self.load_active_adventure(phone_number, episode_id)
        if active:
            return active

        first_scene = episode["scenes"][0]
        adventure = Adventure(
            phone_number=phone_number,
            episode_id=episode_id,
            current_scene_id=first_scene["scene_id"],
            status=AdventureStatus.ACTIVE,
            mistakes=0,
        )
        db.session.add(adventure)
        db.session.commit()
        self.sms_service.send_scene(phone_number, first_scene)
        return adventure

    def load_active_adventure(self, phone_number, episode_id=None):
        query = Adventure.query.filter_by(phone_number=phone_number).filter(
            Adventure.status != AdventureStatus.COMPLETED
        )
        if episode_id:
            query = query.filter_by(episode_id=episode_id)
        return query.first()

    def advance_scene(self, adventure):
        next_scene = self.story_service.get_next_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        if next_scene is None:
            return self.complete_adventure(adventure)

        adventure.current_scene_id = next_scene["scene_id"]
        adventure.status = AdventureStatus.ACTIVE
        adventure.next_available_at = None
        db.session.commit()
        self.sms_service.send_scene(adventure.phone_number, next_scene)
        return adventure

    def apply_penalty(self, adventure):
        adventure.mistakes += 1
        adventure.status = AdventureStatus.PENALTY
        adventure.next_available_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
            minutes=PENALTY_MINUTES
        )
        db.session.commit()
        self.sms_service.send_failure(adventure.phone_number)
        return adventure

    def complete_adventure(self, adventure):
        adventure.status = AdventureStatus.COMPLETED
        adventure.completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        adventure.next_available_at = None
        db.session.commit()
        self.sms_service.send_sms(
            adventure.phone_number,
            "Episode complete. You escaped Platform 13!",
        )
        return adventure

    def validate_answer(self, adventure, answer):
        scene = self.story_service.get_scene(adventure.episode_id, adventure.current_scene_id)
        question = scene["question"]
        normalized = str(answer).strip().upper()
        valid_answers = set(str(key).upper() for key in question.get("options", {}).keys())
        valid_answers.update({"GO", "NEXT"} if not question.get("options") else set())
        if normalized not in valid_answers:
            return "invalid"
        correct = str(question["correct"]).strip().upper()
        return "correct" if normalized == correct else "wrong"
