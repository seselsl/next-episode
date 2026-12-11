from datetime import datetime, timedelta, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from flask import current_app
from sqlalchemy import update

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus
from app.services.adventure_service import AdventureService
from app.services.retention_service import purge_inactive_message_logs

scheduler = BackgroundScheduler(timezone="UTC")


def send_reminders(app):
    with app.app_context():
        if not app.config.get("REMINDERS_ENABLED", False):
            return
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        due = Adventure.query.filter(
            Adventure.status == AdventureStatus.ACTIVE,
            Adventure.next_available_at <= now,
            Adventure.is_paused.is_(False),
        ).all()
        service = AdventureService()
        for adventure in due:
            service.resend_question_only(adventure)


def release_due_episodes(app):
    with app.app_context():
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        due = Adventure.query.filter(
            Adventure.status == AdventureStatus.WAITING_EPISODE,
            Adventure.next_episode_available_at <= now,
            Adventure.sms_consent.is_(True),
            Adventure.is_paused.is_(False),
        ).all()
        service = AdventureService()
        for adventure in due:
            allowed_at = service.next_allowed_message_time(adventure, now)
            if allowed_at > now:
                adventure.next_episode_available_at = allowed_at
                db.session.commit()
                current_app.logger.info(
                    "Episode release deferred for adventure %s until %s UTC "
                    "during quiet hours",
                    adventure.id,
                    allowed_at.isoformat(),
                )
                continue
            can_unlock = service.can_unlock_next_episode(adventure)
            claimed = db.session.execute(
                update(Adventure)
                .where(
                    Adventure.id == adventure.id,
                    Adventure.status == AdventureStatus.WAITING_EPISODE,
                    Adventure.next_episode_available_at <= now,
                    Adventure.sms_consent.is_(True),
                    Adventure.is_paused.is_(False),
                )
                .values(status=AdventureStatus.RELEASING_EPISODE)
            )
            if claimed.rowcount != 1:
                db.session.rollback()
                continue
            db.session.commit()
            try:
                if can_unlock:
                    if not service.start_next_episode(adventure):
                        adventure.status = AdventureStatus.PAYWALL
                        adventure.next_episode_available_at = None
                        service.send_renewal_offer(adventure)
                        db.session.commit()
                else:
                    adventure.status = AdventureStatus.PAYWALL
                    adventure.next_episode_available_at = None
                    service.send_renewal_offer(adventure)
                    db.session.commit()
            except Exception:
                db.session.rollback()
                adventure = db.session.get(Adventure, adventure.id)
                adventure.status = AdventureStatus.WAITING_EPISODE
                adventure.next_episode_available_at = (
                    now + timedelta(minutes=1)
                )
                db.session.commit()
                current_app.logger.exception(
                    "Could not release due episode for adventure %s",
                    adventure.id,
                )


def purge_inactive_logs(app):
    with app.app_context():
        removed = purge_inactive_message_logs()
        if removed:
            current_app.logger.info("Retention purge removed %s SMS log rows", removed)


def start_scheduler(app):
    if scheduler.running:
        return
    scheduler.add_job(
        purge_inactive_logs,
        "cron",
        hour=3,
        minute=30,
        args=[app],
        id="purge_inactive_logs",
        replace_existing=True,
    )
    if app.config.get("REMINDERS_ENABLED", False):
        scheduler.add_job(
            send_reminders,
            "interval",
            minutes=1,
            args=[app],
            id="send_question_reminders",
            replace_existing=True,
        )
    else:
        if scheduler.get_job("send_question_reminders"):
            scheduler.remove_job("send_question_reminders")
    scheduler.add_job(
        release_due_episodes,
        "interval",
        minutes=1,
        args=[app],
        id="release_due_episodes",
        replace_existing=True,
    )
    scheduler.start()
