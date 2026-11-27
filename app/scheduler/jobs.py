from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus
from app.services.adventure_service import AdventureService

scheduler = BackgroundScheduler(timezone="UTC")


def resume_penalties(app):
    with app.app_context():
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        due = Adventure.query.filter(
            Adventure.status == AdventureStatus.PENALTY,
            Adventure.next_available_at <= now,
        ).all()
        service = AdventureService()
        for adventure in due:
            adventure.status = AdventureStatus.ACTIVE
            adventure.next_available_at = None
            db.session.commit()
            scene = service.story_service.get_scene(
                adventure.episode_id, adventure.current_scene_id
            )
            service.sms_service.send_scene(adventure.phone_number, scene)


def start_scheduler(app):
    if scheduler.running:
        return
    scheduler.add_job(
        resume_penalties,
        "interval",
        minutes=1,
        args=[app],
        id="resume_penalties",
        replace_existing=True,
    )
    scheduler.start()
