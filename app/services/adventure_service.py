from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import current_app
from sqlalchemy import update

from app.extensions import db
from app.models.adventure import (
    Adventure,
    AdventureStatus,
    EpisodeCompletion,
    QuestionUsage,
    SeasonPurchase,
)
from app.services.episode_pass_service import (
    can_unlock_episode,
    unlock_episode,
)
from app.services.question_service import QuestionService
from app.services.phone_service import normalize_phone_number
from app.services.retention_service import is_suppressed
from app.services.sms_service import SmsService
from app.services.story_service import StoryService


REMINDER_MINUTES = 10
ALLOWED_DELIVERY_TIMES = {"17:00", "18:00", "19:13", "19:30", "20:00"}
DEFAULT_DELIVERY_TIME = "19:13"
DEFAULT_DELIVERY_TIMEZONE = "Europe/London"
QUIET_HOURS_START = "21:00"
QUIET_HOURS_END = "08:00"
class AdventureService:
    def __init__(self):
        self.story_service = StoryService()
        self.question_service = QuestionService()
        self.sms_service = SmsService()

    @staticmethod
    def _utc_now():
        return datetime.now(timezone.utc).replace(tzinfo=None)

    def create_adventure(
        self, phone_number, episode_id="platform13_split_ep1", player_name=None,
        sms_consent=False, delivery_target="parent",
        delivery_time=DEFAULT_DELIVERY_TIME,
        delivery_timezone=DEFAULT_DELIVERY_TIMEZONE, parent_phone_number=None,
    ):
        phone_number = normalize_phone_number(phone_number)
        if phone_number is None:
            raise ValueError("phone_number must include a valid country code")
        if episode_id == "platform13_ep1":
            episode_id = "platform13_split_ep1"
        if delivery_target not in {"parent", "child"}:
            raise ValueError("delivery_target must be 'parent' or 'child'")
        if parent_phone_number is not None:
            parent_phone_number = normalize_phone_number(parent_phone_number)
            if parent_phone_number is None:
                raise ValueError("parent_phone_number must include a valid country code")
        if delivery_target == "child" and (
            parent_phone_number is None or parent_phone_number == phone_number
        ):
            raise ValueError("A separate parent phone number is required for child delivery")
        if delivery_target == "parent":
            parent_phone_number = phone_number
        if delivery_time not in ALLOWED_DELIVERY_TIMES:
            raise ValueError("delivery_time is not an available adventure time")
        if is_suppressed(phone_number) or (
            parent_phone_number and is_suppressed(parent_phone_number)
        ):
            raise ValueError(
                "A number has opted out of messages. Text START from that number, "
                "then sign up again."
            )
        try:
            ZoneInfo(delivery_timezone)
        except (KeyError, TypeError, ValueError):
            raise ValueError("delivery_timezone must be a valid IANA timezone")
        episode = self.story_service.load_episode(episode_id)
        active = self.load_active_adventure(phone_number, episode_id)
        if active is None and episode_id.startswith("platform13_split_ep"):
            candidates = Adventure.query.filter(
                Adventure.episode_id.like("platform13%"),
                Adventure.status.notin_([
                    AdventureStatus.COMPLETED, AdventureStatus.OPTED_OUT,
                ]),
            ).order_by(Adventure.started_at.desc()).all()
            active = next(
                (
                    candidate for candidate in candidates
                    if normalize_phone_number(candidate.phone_number) == phone_number
                ),
                None,
            )
        if active:
            current_app.logger.info(
                "Quick start reused active adventure %s for destination ending in %s; "
                "the opening scene was not resent",
                active.id,
                self.sms_service.destination_hint(phone_number),
            )
            active.opening_message_status = "reused"
            return active
        if episode_id.startswith("platform13_ep"):
            raise ValueError("Original Platform 13 episodes are only available to existing adventures")
        if episode_id.startswith("platform13_split_ep") and episode_id != "platform13_split_ep1":
            raise ValueError("Start Platform 13 at episode 1")

        first_scene = episode["scenes"][0]
        adventure = Adventure(
            phone_number=phone_number,
            player_name=player_name,
            delivery_target=delivery_target,
            parent_phone_number=parent_phone_number,
            delivery_time=delivery_time,
            delivery_timezone=delivery_timezone,
            sms_consent=sms_consent,
            consented_at=self._utc_now() if sms_consent else None,
            episode_id=episode_id,
            episode_number=self.story_service.get_episode_number(episode_id),
            current_scene_id=first_scene["scene_id"],
            status=AdventureStatus.ACTIVE,
            mistakes=0,
            episode_available_at=self._utc_now(),
            last_episode_sent_at=self._utc_now(),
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
        normalized_phone_number = normalize_phone_number(phone_number)
        query = Adventure.query.filter(
            Adventure.status.notin_([
                AdventureStatus.COMPLETED,
                AdventureStatus.OPTED_OUT,
            ])
        )
        if episode_id:
            query = query.filter_by(episode_id=episode_id)
        adventures = query.order_by(Adventure.started_at.desc()).all()
        return next(
            (
                adventure
                for adventure in adventures
                if normalize_phone_number(adventure.phone_number)
                == normalized_phone_number
            ),
            None,
        )

    def has_season_access(self, phone_number, episode_id):
        episode = self.story_service.load_episode(episode_id)
        return can_unlock_episode(phone_number, episode)

    def get_season_purchase(self, phone_number, episode_id):
        episode = self.story_service.load_episode(episode_id)
        return SeasonPurchase.query.filter_by(
            phone_number=phone_number,
            world=episode.get("world"),
            season=episode.get("season"),
        ).first()

    def can_unlock_next_episode(self, adventure):
        next_episode = self.story_service.get_next_episode(adventure.episode_id)
        return (
            next_episode is not None
            and can_unlock_episode(adventure.phone_number, next_episode)
        )

    def purchase_episode(self, adventure):
        episode = self.story_service.load_episode(adventure.episode_id)
        if episode.get("next_episode_id") and getattr(adventure, "status", None) in {
            AdventureStatus.WAITING_EPISODE,
            AdventureStatus.PAYWALL,
            AdventureStatus.COMPLETED,
        }:
            return self.story_service.get_next_episode(adventure.episode_id)
        return episode

    def start_next_episode(self, adventure, send_message=True):
        next_episode = self.story_service.get_next_episode(adventure.episode_id)
        if next_episode is None:
            adventure.status = AdventureStatus.COMPLETED
            adventure.next_episode_available_at = None
            db.session.commit()
            return None
        if send_message and not unlock_episode(
            adventure.phone_number, next_episode
        ):
            return None
        first_scene = next_episode["scenes"][0]
        adventure.episode_id = next_episode["episode_id"]
        adventure.episode_number = self.story_service.get_episode_number(
            next_episode["episode_id"]
        )
        adventure.current_scene_id = first_scene["scene_id"]
        adventure.status = AdventureStatus.ACTIVE
        adventure.question_attempts = 0
        adventure.current_question_id = None
        adventure.completed_at = None
        adventure.next_episode_available_at = None
        adventure.episode_available_at = self._utc_now()
        adventure.last_episode_sent_at = (
            self._utc_now() if send_message else None
        )
        question = self.select_scene_question(adventure, first_scene)
        self._schedule_reminder(adventure)
        if send_message:
            try:
                personalized_scene = self.personalize_scene(
                    first_scene, adventure.player_name
                )
                self.sms_service.send_scene(
                    adventure.phone_number, personalized_scene, question
                )
            except Exception:
                db.session.rollback()
                raise
            if first_scene.get("reveal"):
                self.complete_adventure(adventure, None)
                return next_episode
        db.session.commit()
        return next_episode

    def request_next_episode(self, adventure, respect_pause=False):
        awaiting = self.continuation_message(adventure)
        if adventure.status not in {
            AdventureStatus.WAITING_EPISODE,
            AdventureStatus.COMPLETED,
            AdventureStatus.PAYWALL,
        } and not awaiting:
            return "active"
        next_episode = self.story_service.get_next_episode(
            adventure.episode_id
        )
        if next_episode is None:
            return "awaiting_continuation" if awaiting else "season_complete"
        previous_status = adventure.status
        episode_id = adventure.episode_id
        claim = update(Adventure).where(
            Adventure.id == adventure.id,
            Adventure.status == previous_status,
            Adventure.episode_id == episode_id,
        )
        if respect_pause:
            claim = claim.where(Adventure.is_paused.is_(False))
        claimed = db.session.execute(claim.values(status=AdventureStatus.RELEASING_EPISODE))
        if claimed.rowcount != 1:
            db.session.rollback()
            if respect_pause and adventure.is_paused:
                return "paused"
            return "active"
        db.session.commit()
        try:
            if self.start_next_episode(adventure):
                return "started"
            adventure.status = AdventureStatus.PAYWALL
            adventure.next_episode_available_at = None
            db.session.commit()
            return "purchase_required"
        except Exception:
            db.session.rollback()
            db.session.execute(
                update(Adventure)
                .where(
                    Adventure.id == adventure.id,
                    Adventure.status == AdventureStatus.RELEASING_EPISODE,
                    Adventure.episode_id == episode_id,
                )
                .values(status=previous_status)
            )
            db.session.commit()
            raise

    def activate_purchase(self, adventure):
        next_episode = self.story_service.get_next_episode(adventure.episode_id)
        if next_episode is None:
            adventure.status = AdventureStatus.COMPLETED
            db.session.commit()
            return "season_complete"
        if not can_unlock_episode(adventure.phone_number, next_episode):
            return "purchase_required"
        release_at = self.next_scheduled_release(adventure)
        if release_at <= self._utc_now() and not adventure.is_paused:
            result = self.request_next_episode(adventure, respect_pause=True)
            if result != "paused":
                return result
        adventure.status = AdventureStatus.WAITING_EPISODE
        adventure.next_episode_available_at = release_at
        db.session.commit()
        return "waiting"

    def next_scheduled_release(self, adventure):
        local_timezone = ZoneInfo(
            adventure.delivery_timezone or DEFAULT_DELIVERY_TIMEZONE
        )
        hour, minute = map(
            int,
            (adventure.delivery_time or DEFAULT_DELIVERY_TIME).split(":"),
        )
        base = adventure.episode_available_at or self._utc_now()
        if base.tzinfo is None:
            base = base.replace(tzinfo=timezone.utc)
        local_base = base.astimezone(local_timezone)
        scheduled = (local_base + timedelta(days=1)).replace(
            hour=hour, minute=minute, second=0, microsecond=0
        )
        return scheduled.astimezone(timezone.utc).replace(tzinfo=None)

    def reschedule_pending_episode(self, adventure):
        release = self.next_scheduled_release(adventure)
        now = self._utc_now()
        if release <= now:
            local_timezone = ZoneInfo(
                adventure.delivery_timezone or DEFAULT_DELIVERY_TIMEZONE
            )
            local_now = now.replace(tzinfo=timezone.utc).astimezone(local_timezone)
            hour, minute = map(int, adventure.delivery_time.split(":"))
            next_slot = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if next_slot <= local_now:
                next_slot += timedelta(days=1)
            release = next_slot.astimezone(timezone.utc).replace(tzinfo=None)
        adventure.next_episode_available_at = self.next_allowed_message_time(
            adventure, release
        )

    def next_allowed_message_time(self, adventure, from_time=None):
        local_timezone = ZoneInfo(
            adventure.delivery_timezone or DEFAULT_DELIVERY_TIMEZONE
        )
        candidate = from_time or self._utc_now()
        if candidate.tzinfo is None:
            candidate = candidate.replace(tzinfo=timezone.utc)
        local_candidate = candidate.astimezone(local_timezone)
        quiet_start_hour, quiet_start_minute = map(
            int, QUIET_HOURS_START.split(":")
        )
        quiet_end_hour, quiet_end_minute = map(
            int, QUIET_HOURS_END.split(":")
        )
        local_minutes = local_candidate.hour * 60 + local_candidate.minute
        start_minutes = quiet_start_hour * 60 + quiet_start_minute
        end_minutes = quiet_end_hour * 60 + quiet_end_minute
        in_quiet_hours = (
            local_minutes >= start_minutes or local_minutes < end_minutes
        )
        if not in_quiet_hours:
            return candidate.replace(tzinfo=None)
        next_morning = local_candidate.replace(
            hour=quiet_end_hour,
            minute=quiet_end_minute,
            second=0,
            microsecond=0,
        )
        if local_minutes >= start_minutes:
            next_morning += timedelta(days=1)
        return next_morning.astimezone(timezone.utc).replace(tzinfo=None)

    def is_within_quiet_hours(self, adventure, at_time=None):
        candidate = at_time or self._utc_now()
        allowed = self.next_allowed_message_time(adventure, candidate)
        comparable = candidate.replace(tzinfo=None) if candidate.tzinfo else candidate
        return allowed != comparable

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

    def continuation_message(self, adventure):
        if adventure.status != AdventureStatus.ACTIVE:
            return None
        episode = self.story_service.load_episode(adventure.episode_id)
        message = episode.get("awaiting_continuation_message")
        if message and EpisodeCompletion.query.filter_by(
            adventure_id=adventure.id, episode_id=adventure.episode_id
        ).first():
            return message
        return None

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
        db.session.commit()
        return adventure

    def process_answer(self, adventure, answer):
        if adventure.status == AdventureStatus.PAYWALL:
            return "paywall"
        message = self.continuation_message(adventure)
        if message:
            self.sms_service.send_sms(adventure.phone_number, message)
            db.session.commit()
            return "awaiting_continuation"
        scene = self.story_service.get_scene(
            adventure.episode_id, adventure.current_scene_id
        )
        if scene.get("reveal"):
            self.sms_service.send_scene(adventure.phone_number, scene)
            return self.complete_adventure(adventure, None)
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
        if scene.get("on_wrong_complete"):
            adventure.hints_used += 1
            adventure.questions_answered += 1
            self.complete_adventure(
                adventure, self.sms_service.format_wrong_completion(scene, question)
            )
            return "continued"
        adventure.questions_answered += 1
        db.session.commit()
        self.load_next_scene(
            adventure,
            self.sms_service.format_answer_reveal(question, scene["on_success"]),
        )
        return "continued"

    def _schedule_reminder(self, adventure):
        if not current_app.config.get("REMINDERS_ENABLED", False):
            adventure.next_available_at = None
            return
        adventure.next_available_at = self._utc_now() + timedelta(
            minutes=REMINDER_MINUTES
        )

    def resend_question_only(self, adventure):
        if not current_app.config.get("REMINDERS_ENABLED", False):
            adventure.next_available_at = None
            db.session.commit()
            return adventure
        allowed_at = self.next_allowed_message_time(adventure)
        if allowed_at > self._utc_now():
            adventure.next_available_at = allowed_at
            db.session.commit()
            current_app.logger.info(
                "Reminder deferred for adventure %s until %s UTC during quiet hours",
                adventure.id,
                allowed_at.isoformat(),
            )
            return adventure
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
        if on_success:
            self.sms_service.send_sms(adventure.phone_number, on_success)

        next_episode = self.story_service.get_next_episode(adventure.episode_id)
        current_episode = self.story_service.load_episode(adventure.episode_id)
        adventure.completed_at = self._utc_now()
        adventure.next_available_at = None
        adventure.current_question_id = None
        existing_completion = EpisodeCompletion.query.filter_by(
            adventure_id=adventure.id,
            episode_id=adventure.episode_id,
        ).first()
        if existing_completion is None:
            db.session.add(
                EpisodeCompletion(
                    adventure_id=adventure.id,
                    phone_number=adventure.phone_number,
                    episode_id=adventure.episode_id,
                    world=current_episode.get("world"),
                    season=current_episode.get("season"),
                    episode_number=adventure.episode_number,
                    completed_at=adventure.completed_at,
                )
            )
        if current_episode.get("awaiting_continuation_message"):
            adventure.status = AdventureStatus.ACTIVE
            adventure.completed_at = None
            adventure.next_episode_available_at = None
        elif next_episode is None:
            adventure.status = AdventureStatus.COMPLETED
            adventure.next_episode_available_at = None
        else:
            adventure.status = AdventureStatus.WAITING_EPISODE
            adventure.next_episode_available_at = (
                self.next_scheduled_release(adventure)
            )
        db.session.commit()
        return adventure

    def send_renewal_offer(self, adventure):
        """Send the pass offer only to the verified billing (parent) number."""
        billing_phone = adventure.billing_phone_number
        if billing_phone is None:
            return None
        return self.sms_service.send_sms(billing_phone, self.renewal_offer_message())

    @staticmethod
    def renewal_offer_message():
        return (
            "Next Episode: your available episodes are finished. Continue with a "
            "7 Episode Pass (GBP 2.99), 30 Episode Pass (GBP 8.99), or Full Season "
            "Pass (GBP 20.99) in the Adventure Centre. Reply STOP to opt out."
        )
