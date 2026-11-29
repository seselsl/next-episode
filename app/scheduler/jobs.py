from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler

from app.models.adventure import Adventure, AdventureStatus
from app.services.adventure_service import AdventureService

scheduler = BackgroundScheduler(timezone="UTC")


def send_reminders(app):
    with app.app_context():
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        due = Adventure.query.filter(
            Adventure.status == AdventureStatus.ACTIVE,
            Adventure.next_available_at <= now,
        ).all()
        service = AdventureService()
        for adventure in due:
            service.resend_question_only(adventure)


def start_scheduler(app):
    if scheduler.running:
        return
    scheduler.add_job(
        send_reminders,
        "interval",
        minutes=1,
        args=[app],
        id="send_question_reminders",
        replace_existing=True,
    )
    scheduler.start()
