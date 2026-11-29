from datetime import datetime, timedelta, timezone

from flask import current_app

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    QuestionUsage,
    SeasonPurchase,
)
from app.services.question_service import QuestionService
from app.services.sms_service import SmsService
from app.services.story_service import StoryService


REMINDER_MINUTES = 10
PAYWALL_MESSAGE = (
    "Trial complete. You have reached the end of the free preview.\n\n"
    "Reply BUY or NEXT to unlock the current season for 1.99 pounds."
)


class AdventureService:
    def __init__(self):
        self.story_service = StoryService()
        self.question_service = QuestionService()
        self.sms_service = SmsService()

    @staticmethod
    def _utc_now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def create_adventure(
        self, phone_number, episode_id="platform13_ep1", player_name=None,
        sms_consent=False
    ):
        episode = self.story_service.load_episode(episode_id)
        active = self.load_active_adventure(phone_number, episode_id)
        if active:
            current_app.logger.info(
                "Quick start reused active adventure %s for destination ending in %s; "
                "the opening scene was not resent",
                active.id,
                self.sms_service.destination_hint(phone_number),
            )
            active.opening_message_status = "reused"
            return active

        first_scene = episode["scenes"][0]
        adventure = Adventure(
            phone_number=phone_number,
            player_name=player_name,
            sms_consent=sms_consent,
            consented_at=self._utc_now() if sms_consent else None,
            episode_id=episode_id,
            current_scene_id=first_scene["scene_id"],
            status=AdventureStatus.ACTIVE,
            mistakes=0,
        )
        db.session.add(adventure)
        db.session.flush()
        question = self.select_scene_question(adventure, first_scene)
        self._schedule_reminder(adventure)
        current_app.logger.info(
            "Starting adventure %s for destination %s and sending scene %s",
            adventure.id,
            self.sms_service.destination_hint(phone_number),
            first_scene["scene_id"],
        )
        personalized_scene = self.personalize_scene(first_scene, player_name)
        try:
            message = self.sms_service.send_scene(
                phone_number, personalized_scene, question
            )
        except Exception:
            db.session.rollback()
            raise
        db.session.commit()
        adventure.opening_message_status = "sent"
        return adventure

    @staticmethod
    def personalize_scene(scene, player_name):
        if not player_name:
            return scene
        personalized = dict(scene)
        personalized["message"] = scene["message"].replace(
            "[YOUR NAME]", player_name
        )
        return personalized

    def load_active_adventure(self, phone_number, episode_id=None):
        query = Adventure.query.filter_by(phone_number=phone_number).filter(
            Adventure.status.notin_([
                AdventureStatus.COMPLETED,
                AdventureStatus.OPTED_OUT,
            ])
        )
        if episode_id:
            query = query.filter_by(episode_id=episode_id)
        return query.first()

    def has_season_access(self, phone_number, episode_id):
        episode = self.story_service.load_episode(episode_id)
        return (
            SeasonPurchase.query.filter_by(
                phone_number=phone_number,
                world=episode.get("world"),
                season=episode.get("season"),
            ).first()
            is not None
        )

    def select_scene_question(self, adventure, scene):
        if scene.get("reveal"):
            adventure.current_question_id = None
            return None
        question_service = self.story_service.question_service_for_episode(
            adventure.episode_id
        )
        fixed_id = scene.get("question_id")
        if fixed_id:
            question = question_service.load_question(fixed_id)
        else:
            used_ids = [
                row.question_id
                for row in QuestionUsage.query.filter_by(
                    phone_number=adventure.phone_number
                ).all()
            ]
            question = question_service.select_question(
                scene["question_type"],
                scene["difficulty"],
                excluded_ids=used_ids,
            )
        adventure.current_question_id = question["question_id"]
        db.session.add(
            QuestionUsage(
                phone_number=adventure.phone_number,
                adventure_id=adventure.id,
                question_id=question["question_id"],
            )
        )
        return question

    def load_current_question(self, adventure):
        if not adventure.current_question_id:
            return None
        return self.story_service.question_service_for_episode(
            adventure.episode_id
        ).load_question(adventure.current_question_id)

    def load_next_scene(self, adventure, on_success=None, bypass_paywall=False):
        episode = self.story_service.load_episode(adventure.episode_id)
        scene_index = next(
            (
                index
                for index, scene in enumerate(episode["scenes"])
                if scene["scene_id"] == adventure.current_scene_id
            ),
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
            and not adventure.purchased
            and not self.has_season_access(
                adventure.phone_number, adventure.episode_id
            )
            and trial_scene_count
            and scene_index + 1 >= trial_scene_count
        ):
            adventure.status = AdventureStatus.PAYWALL
            adventure.next_available_at = None
            db.session.commit()
            message = f"{on_success}\n\n{PAYWALL_MESSAGE}" if on_success else PAYWALL_MESSAGE
            self.sms_service.send_sms(adventure.phone_number, message)
            return adventure

        adventure.current_scene_id = next_scene["scene_id"]
        adventure.status = AdventureStatus.ACTIVE
        adventure.question_attempts = 0
        adventure.current_question_id = None
        question = self.select_scene_question(adventure, next_scene)
        self._schedule_reminder(adventure)
        db.session.commit()
        if next_scene.get("reveal"):
            message = (
                f"{on_success}\n\n{next_scene['message']}"
                if on_success
                else next_scene["message"]
            )
            return self.complete_adventure(adventure, message)
        if on_success:
            self.sms_service.send_transition(
                adventure.phone_number, on_success, next_scene, question
            )
        else:
            self.sms_service.send_scene(adventure.phone_number, next_scene, question)
        return adventure

    def process_answer(self, adventure, answer):
        if adventure.status == AdventureStatus.PAYWALL:
            return "paywall"
        scene = self.story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        if scene.get("reveal"):
            return self.complete_adventure(adventure, scene["message"])
        question = self.load_current_question(adventure)
        if question is None:
            question = self.select_scene_question(adventure, scene)
            db.session.commit()
        result = self.story_service.question_service_for_episode(
            adventure.episode_id
        ).validate_answer(
            question["question_id"], answer
        )
        if result == "invalid":
            return result

        adventure.question_attempts += 1
        adventure.next_available_at = None
        if result == "correct":
            adventure.questions_answered += 1
            db.session.commit()
            self.load_next_scene(adventure, scene["on_success"])
            return "correct"

        adventure.mistakes += 1
        if question["type"] == "story_choice":
            raise AssertionError("Story choice should accept every option")
        if adventure.question_attempts == 1:
            adventure.hints_used += 1
            self._schedule_reminder(adventure)
            db.session.commit()
            self.sms_service.send_hint_retry(
                adventure.phone_number,
                question,
                question["hint"],
                scene["on_failure"],
            )
            return "retry"

        adventure.questions_answered += 1
        db.session.commit()
        correct_key = question["correct"]
        correct_text = question["options"][correct_key]
        self.load_next_scene(
            adventure,
            (
                f"Correct answer: {correct_key}) {correct_text}\n\n"
                f"{scene['on_success']}"
            ),
        )
        return "continued"

    def _schedule_reminder(self, adventure):
        adventure.next_available_at = self._utc_now() + timedelta(
            minutes=REMINDER_MINUTES
        )

    def resend_question_only(self, adventure):
        question = self.load_current_question(adventure)
        if question:
            try:
                self.sms_service.send_question_only(
                    adventure.phone_number, question
                )
            except Exception:
                db.session.rollback()
                self._schedule_reminder(adventure)
                db.session.commit()
                current_app.logger.exception(
                    "Reminder SMS failed for adventure %s; retry scheduled",
                    adventure.id,
                )
                return adventure
        adventure.next_available_at = None
        db.session.commit()
        return adventure

    def complete_adventure(self, adventure, on_success):
        adventure.status = AdventureStatus.COMPLETED
        adventure.completed_at = self._utc_now()
        adventure.next_available_at = None
        adventure.current_question_id = None
        db.session.commit()
        if on_success:
            self.sms_service.send_sms(adventure.phone_number, on_success)
        return adventure
