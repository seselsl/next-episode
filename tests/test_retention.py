from datetime import datetime, timedelta

import pytest

from app.extensions import db
from app.models.adventure import Adventure, SmsMessageLog, SmsSuppression
from app.services.adventure_service import AdventureService
from app.services.retention_service import (
    is_suppressed, purge_inactive_message_logs,
)
from app.services.sms_service import SmsService
from app.webhooks.twilio import handle_keyword

PHONE = "+447700900555"


def test_stop_keeps_only_a_hashed_permanent_suppression_record(app):
    with app.app_context():
        db.session.add(Adventure(
            phone_number=PHONE, delivery_target="parent", sms_consent=True,
            episode_id="platform13_ep1", current_scene_id="P13-E1-S1",
        ))
        db.session.commit()
        handle_keyword(PHONE, "STOP")
        Adventure.query.delete()
        db.session.commit()

        assert is_suppressed(PHONE)
        assert PHONE not in SmsSuppression.query.one().phone_hash
        assert SmsService().send_sms(PHONE, "hello") is None
        with pytest.raises(ValueError, match="opted out"):
            AdventureService().create_adventure(PHONE, sms_consent=True)

        assert "again" in handle_keyword(PHONE, "start")
        assert not is_suppressed(PHONE)


def test_purge_removes_only_logs_of_numbers_inactive_for_a_year(app):
    now = datetime(2026, 12, 4)
    old = now - timedelta(days=400)
    with app.app_context():
        for phone, created in [
            ("+447700900001", old),
            ("+447700900002", old),
            ("+447700900002", now - timedelta(days=5)),
        ]:
            db.session.add(SmsMessageLog(
                direction="inbound", phone_number=phone, status="received",
                body_length=1, created_at=created,
            ))
        db.session.commit()

        purge_inactive_message_logs(now)

        assert {log.phone_number for log in SmsMessageLog.query} == {"+447700900002"}
        assert SmsMessageLog.query.count() == 2
