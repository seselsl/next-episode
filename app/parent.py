import hashlib
import hmac
import re
import secrets
from datetime import timezone
from zoneinfo import ZoneInfo

from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request,
    session, url_for,
)
from sqlalchemy import update
from twilio.base.exceptions import TwilioRestException

from app.extensions import db
from app.models.adventure import Adventure, AdventureStatus, EpisodePass, SmsMessageLog
from app.services.adventure_service import ALLOWED_DELIVERY_TIMES, AdventureService
from app.services.episode_pass_service import PRODUCTS, can_unlock_episode
from app.services.payment_service import PASS_NAMES, PaymentService
from app.services.retention_service import is_suppressed
from app.services.sms_service import SmsConfigurationError, SmsService


parent_bp = Blueprint("parent", __name__, url_prefix="/parent")
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{32}\Z")


def _dashboard_secret_is_configured():
    from app import _is_production

    secret = current_app.config.get("SECRET_KEY")
    return bool(secret) and (
        not _is_production(current_app)
        or (secret != "dev-secret-change-me" and len(secret) >= 32)
    )


def send_dashboard_link(adventure):
    if not _dashboard_secret_is_configured():
        raise RuntimeError("Set a strong SECRET_KEY for the parent dashboard.")
    public_base_url = current_app.config.get("PUBLIC_BASE_URL")
    if not public_base_url:
        raise RuntimeError("Set PUBLIC_BASE_URL to send parent dashboard links.")
    base_url = PaymentService._validated_base_url(public_base_url)
    if not adventure.parent_phone_number:
        raise ValueError("A parent phone number is required for dashboard access")
    token = secrets.token_urlsafe(24)
    adventure.dashboard_token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    if is_suppressed(adventure.parent_phone_number):
        raise RuntimeError("Parent phone number has opted out of messages.")
    SmsService().send_sms(
        adventure.parent_phone_number,
        f"Your private Next Episode parent dashboard: {base_url}/parent/{token}\n"
        "Keep this link private.",
    )
    db.session.commit()


def try_send_dashboard_link(adventure):
    try:
        send_dashboard_link(adventure)
    except (RuntimeError, ValueError, SmsConfigurationError, TwilioRestException) as exc:
        db.session.rollback()
        current_app.logger.warning(
            "Parent dashboard link could not be sent for adventure %s "
            "(error_type=%s, provider_code=%s%s)",
            adventure.id, type(exc).__name__, getattr(exc, "code", None),
            # Configuration errors are fixed messages; provider errors may echo user data.
            f", reason={exc}" if isinstance(exc, (RuntimeError, ValueError)) else "",
        )
        return "failed"
    if current_app.config.get("TWILIO_SMS_TEST_MODE"):
        return "simulated"
    return "sent"


def _adventure_for_token(token):
    if not _dashboard_secret_is_configured():
        abort(503, "Parent dashboard is not configured")
    if not TOKEN_PATTERN.fullmatch(token):
        abort(404)
    token_hash = hashlib.sha256(token.encode("ascii")).hexdigest()
    adventure = Adventure.query.filter_by(dashboard_token_hash=token_hash).first()
    if adventure is None:
        abort(404)
    return adventure


def _check_csrf():
    expected = session.get("parent_csrf", "")
    supplied = request.form.get("csrf_token", "")
    if not expected or not hmac.compare_digest(expected, supplied):
        abort(400, "Invalid form token")


@parent_bp.after_request
def protect_dashboard_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
        "base-uri 'none'; frame-ancestors 'none'"
    )
    return response


@parent_bp.get("/<token>")
def dashboard(token):
    adventure = _adventure_for_token(token)
    if "parent_csrf" not in session:
        session["parent_csrf"] = secrets.token_urlsafe(32)
    service = AdventureService()
    question = (
        service.load_current_question(adventure)
        if adventure.status == AdventureStatus.ACTIVE
        else None
    )
    answer = None
    if question and question.get("correct"):
        key = question["correct"]
        answer = f"{key}) {question['options'][key]}"
    episode = service.story_service.load_episode(adventure.episode_id)
    pass_episode = service.purchase_episode(adventure)
    next_episode = service.story_service.get_next_episode(adventure.episode_id)
    show_upgrade = (
        adventure.sms_consent
        and adventure.status not in {
            AdventureStatus.OPTED_OUT, AdventureStatus.RELEASING_EPISODE,
        }
        and next_episode is not None
        and next_episode.get("world") == pass_episode.get("world")
        and next_episode.get("season") == pass_episode.get("season")
        and not can_unlock_episode(adventure.phone_number, next_episode)
    )
    active_pass = EpisodePass.query.filter_by(
        phone_number=adventure.phone_number,
        world=pass_episode.get("world"),
        replaced_at=None,
    ).first()
    if active_pass and not (
        active_pass.remaining is not None and active_pass.remaining > 0
        or active_pass.remaining is None
        and active_pass.season == int(pass_episode.get("season", 1))
    ):
        active_pass = None
    activity = (
        SmsMessageLog.query.filter(
            SmsMessageLog.phone_number == adventure.phone_number,
            SmsMessageLog.created_at >= adventure.started_at,
        )
        .order_by(SmsMessageLog.created_at.desc(), SmsMessageLog.id.desc())
        .limit(30)
        .all()
    )
    scheduled = adventure.next_episode_available_at
    if scheduled:
        scheduled = scheduled.replace(tzinfo=timezone.utc).astimezone(
            ZoneInfo(adventure.delivery_timezone)
        )
    return render_template(
        "parent_dashboard.html",
        adventure=adventure,
        token=token,
        csrf_token=session["parent_csrf"],
        episode=episode,
        question=question,
        answer=answer,
        active_pass=active_pass,
        pass_name=PASS_NAMES.get(active_pass.product) if active_pass else None,
        purchase_token=(
            PaymentService.create_purchase_token(adventure) if show_upgrade else None
        ),
        purchase_options=[
            (PASS_NAMES[product], f"{price // 100}.{price % 100:02d}")
            for product, (price, _) in PRODUCTS.items()
        ] if show_upgrade else [],
        activity=activity,
        scheduled=scheduled,
        delivery_times=sorted(ALLOWED_DELIVERY_TIMES),
    )


def _update_available_adventure(adventure, values):
    result = db.session.execute(
        update(Adventure)
        .where(
            Adventure.id == adventure.id,
            Adventure.status != AdventureStatus.RELEASING_EPISODE,
        )
        .values(**values)
    )
    if result.rowcount != 1:
        db.session.rollback()
        return False
    db.session.refresh(adventure)
    return True


@parent_bp.post("/<token>/toggle-pause")
def toggle_pause(token):
    adventure = _adventure_for_token(token)
    _check_csrf()
    if not _update_available_adventure(
        adventure, {"is_paused": ~Adventure.is_paused}
    ):
        flash("An episode is being sent. Please try again shortly.", "error")
    else:
        if not adventure.is_paused and adventure.status == AdventureStatus.WAITING_EPISODE:
            AdventureService().reschedule_pending_episode(adventure)
        db.session.commit()
        flash("Story paused." if adventure.is_paused else "Story resumed.", "success")
    return redirect(url_for("parent.dashboard", token=token))


@parent_bp.post("/<token>/schedule")
def schedule(token):
    adventure = _adventure_for_token(token)
    _check_csrf()
    delivery_time = request.form.get("delivery_time")
    if delivery_time not in ALLOWED_DELIVERY_TIMES:
        abort(400, "Invalid delivery time")
    if not _update_available_adventure(adventure, {"delivery_time": delivery_time}):
        flash("An episode is being sent. Please try again shortly.", "error")
    else:
        if adventure.status == AdventureStatus.WAITING_EPISODE:
            AdventureService().reschedule_pending_episode(adventure)
        db.session.commit()
        flash("Delivery time updated.", "success")
    return redirect(url_for("parent.dashboard", token=token))


@parent_bp.post("/<token>/send-now")
def send_now(token):
    adventure = _adventure_for_token(token)
    _check_csrf()
    if not adventure.sms_consent or adventure.status == AdventureStatus.OPTED_OUT:
        flash("Story messages are not enabled for this adventure.", "error")
    else:
        result = AdventureService().request_next_episode(adventure)
        messages = {
            "started": (
                "The next episode was simulated; no SMS was sent."
                if current_app.config.get("TWILIO_SMS_TEST_MODE")
                else "Twilio accepted the next episode for delivery.",
                "success",
            ),
            "active": ("Finish the current episode before starting another.", "error"),
            "purchase_required": ("An episode pass is required for the next episode.", "error"),
            "season_complete": ("There are no more episodes available.", "error"),
            "awaiting_continuation": ("There are no more episodes available.", "error"),
        }
        message, category = messages[result]
        flash(message, category)
    return redirect(url_for("parent.dashboard", token=token))
