from datetime import datetime, timedelta, timezone

from flask import current_app

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus
from app.services.question_service import QuestionService
from app.services.story_service import StoryService
from app.services.sms_service import SmsService


PENALTY_MINUTES = 10
PAYWALL_MESSAGE = (
    "🔒 Trial complete. You've reached the end of the free preview.\n\n"
    "Reply BUY to unlock the rest of Episode 1."
)


class AdventureService:
    def __init__(self):
        self.story_service = StoryService()
        self.question_service = QuestionService()
        self.sms_service = SmsService()

    def create_adventure(self, phone_number, episode_id="platform13_ep1"):
        episode = self.story_service.load_episode(episode_id)
        active = self.load_active_adventure(phone_number, episode_id)
        if active:
            current_app.logger.info(
                "Reusing active adventure %s; the opening scene will not be resent",
                active.id,
            )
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
        current_app.logger.info("Starting adventure %s and sending its opening scene", adventure.id)
        self.sms_service.send_scene(phone_number, first_scene)
        return adventure

    def load_active_adventure(self, phone_number, episode_id=None):
        query = Adventure.query.filter_by(phone_number=phone_number).filter(
            Adventure.status != AdventureStatus.COMPLETED
        )
        if episode_id:
            query = query.filter_by(episode_id=episode_id)
        return query.first()

    def load_next_scene(self, adventure, on_success=None, bypass_paywall=False):
        episode = self.story_service.load_episode(adventure.episode_id)
        scene_index = next(
            (index for index, scene in enumerate(episode["scenes"])
             if scene["scene_id"] == adventure.current_scene_id),
            None,
        )
        if scene_index is None:
            raise KeyError(f"Scene '{adventure.current_scene_id}' not found")
        next_scene = (
            episode["scenes"][scene_index + 1]
            if scene_index + 1 < len(episode["scenes"])
            else None
        )
        if next_scene is None:
            return self.complete_adventure(adventure, on_success)

        trial_scene_count = episode.get("trial_scene_count")
        if (
            not bypass_paywall
            and trial_scene_count
            and scene_index + 1 >= trial_scene_count
        ):
            adventure.status = AdventureStatus.PAYWALL
            db.session.commit()
            message = f"{on_success}\n\n{PAYWALL_MESSAGE}" if on_success else PAYWALL_MESSAGE
            self.sms_service.send_sms(adventure.phone_number, message)
            return adventure

        adventure.current_scene_id = next_scene["scene_id"]
        adventure.status = AdventureStatus.ACTIVE
        adventure.next_available_at = None
        db.session.commit()
        if on_success:
            self.sms_service.send_transition(adventure.phone_number, on_success, next_scene)
        else:
            self.sms_service.send_scene(adventure.phone_number, next_scene)
        return adventure

    def process_answer(self, adventure, answer):
        if adventure.status == AdventureStatus.PAYWALL:
            return "paywall"
        scene = self.story_service.get_scene(adventure.episode_id, adventure.current_scene_id)
        result = self.question_service.validate_answer(scene["question_id"], answer)
        if result == "wrong":
            self.apply_penalty(adventure, scene["on_failure"])
        elif result == "correct":
            self.load_next_scene(adventure, scene["on_success"])
        return result

    def apply_penalty(self, adventure, on_failure):
        adventure.mistakes += 1
        adventure.status = AdventureStatus.PENALTY
        adventure.next_available_at = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
            minutes=PENALTY_MINUTES
        )
        db.session.commit()
        self.sms_service.send_failure(adventure.phone_number, on_failure)
        return adventure

    def resume_adventure(self, adventure):
        adventure.status = AdventureStatus.ACTIVE
        adventure.next_available_at = None
        db.session.commit()
        scene = self.story_service.get_scene(adventure.episode_id, adventure.current_scene_id)
        self.sms_service.send_scene(adventure.phone_number, scene)
        return adventure

    def complete_adventure(self, adventure, on_success):
        adventure.status = AdventureStatus.COMPLETED
        adventure.completed_at = datetime.now(timezone.utc).replace(tzinfo=None)
        adventure.next_available_at = None
        db.session.commit()
        self.sms_service.send_sms(adventure.phone_number, on_success)
        return adventure
