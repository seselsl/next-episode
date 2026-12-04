import hashlib
import hmac
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.adventure import SmsDelivery, SmsMessageLog, SmsSuppression
from app.services.phone_service import normalize_phone_number

RETENTION_DAYS = 365


def suppression_hash(phone_number):
    normalized = normalize_phone_number(phone_number)
    if normalized is None:
        return None
    key = (
        current_app.config.get("SUPPRESSION_HASH_KEY")
        or current_app.config.get("SECRET_KEY")
        or ""
    )
    return hmac.new(
        key.encode("utf-8"), normalized.encode("ascii"), hashlib.sha256
    ).hexdigest()


def is_suppressed(phone_number):
    phone_hash = suppression_hash(phone_number)
    return phone_hash is not None and (
        SmsSuppression.query.filter_by(phone_hash=phone_hash).first() is not None
    )


def add_suppression(phone_number):
    phone_hash = suppression_hash(phone_number)
    if phone_hash is None or is_suppressed(phone_number):
        return
    try:
        with db.session.begin_nested():
            db.session.add(SmsSuppression(phone_hash=phone_hash))
    except IntegrityError:
        pass


def remove_suppression(phone_number):
    phone_hash = suppression_hash(phone_number)
    if phone_hash is not None:
        SmsSuppression.query.filter_by(phone_hash=phone_hash).delete()


def purge_inactive_message_logs(now=None):
    """Delete SMS logs for numbers with no activity in the last RETENTION_DAYS."""
    now = now or datetime.now(timezone.utc).replace(tzinfo=None)
    cutoff = now - timedelta(days=RETENTION_DAYS)
    active_numbers = db.session.query(SmsMessageLog.phone_number).filter(
        SmsMessageLog.created_at >= cutoff,
        SmsMessageLog.phone_number.isnot(None),
    )
    stale_logs = SmsMessageLog.query.filter(
        SmsMessageLog.created_at < cutoff,
        SmsMessageLog.phone_number.is_(None)
        | SmsMessageLog.phone_number.notin_(active_numbers.scalar_subquery()),
    )
    logs_removed = stale_logs.delete(synchronize_session=False)
    deliveries_removed = SmsDelivery.query.filter(
        SmsDelivery.created_at < cutoff,
        SmsDelivery.phone_number.notin_(active_numbers.scalar_subquery()),
    ).delete(synchronize_session=False)
    db.session.commit()
    return logs_removed + deliveries_removed
